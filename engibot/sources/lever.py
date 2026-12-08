
import logging
import re

import httpx

from engibot.models import (
    JobOffer,
    JobType,
    WorkMode,
)

from engibot.sources.base import (
    JobSource,
    SourceError,
)

from engibot.sources.greenhouse import clean_html


logger = logging.getLogger(__name__)


# ==================================================
# CONECTOR LEVER
# ==================================================

class LeverSource(JobSource):

    API_URL_GLOBAL = (
        "https://api.lever.co/v0/postings/{site}"
    )

    API_URL_EU = (
        "https://api.eu.lever.co/v0/postings/{site}"
    )


    def __init__(
        self,
        company: str,
        site: str,
        region: str = "global"
    ):

        if region not in ("global", "eu"):

            raise ValueError(
                "La región debe ser global o eu."
            )

        if not re.fullmatch(r"[a-zA-Z0-9_-]+", site):

            raise ValueError(
                "Identificador de Lever no válido."
            )

        self.company = company
        self.site = site
        self.region = region


    @property
    def name(self) -> str:

        return "lever"


    # ==============================================
    # DIRECCIÓN DE LA API
    # ==============================================

    @property
    def api_url(self) -> str:

        if self.region == "eu":

            return self.API_URL_EU.format(
                site=self.site
            )

        return self.API_URL_GLOBAL.format(
            site=self.site
        )


    # ==============================================
    # CLASIFICACIÓN DEL EMPLEO
    # ==============================================

    def detect_job_type(
        self,
        title: str,
        commitment: str
    ) -> JobType:

        text = f"{title} {commitment}".casefold()

        if re.search(
            r"\b(intern|internship|prácticas|"
            r"becario|becaria|trainee)\b",
            text
        ):

            return JobType.INTERNSHIP

        if re.search(
            r"\b(junior|graduate|entry[\s-]level)\b",
            text
        ):

            return JobType.JUNIOR

        if re.search(
            r"\bfreelance\b",
            text
        ):

            return JobType.FREELANCE

        if re.search(
            r"\b(temporary|temporal)\b",
            text
        ):

            return JobType.TEMPORARY

        if re.search(
            r"\bpart[\s-]time\b"
            r"|\bjornada parcial\b",
            text
        ):

            return JobType.PART_TIME

        if re.search(
            r"\bfull[\s-]time\b"
            r"|\bjornada completa\b",
            text
        ):

            return JobType.FULL_TIME

        return JobType.UNKNOWN


    # ==============================================
    # MODALIDAD DE TRABAJO
    # ==============================================

    def detect_work_mode(
        self,
        workplace_type: str,
        location: str,
        commitment: str
    ) -> WorkMode:

        workplace_type = workplace_type.casefold().strip()

        modes = {
            "remote": WorkMode.REMOTE,
            "hybrid": WorkMode.HYBRID,
            "onsite": WorkMode.ON_SITE,
            "on-site": WorkMode.ON_SITE,
        }

        if workplace_type in modes:

            return modes[workplace_type]

        text = f"{location} {commitment}".casefold()

        if re.search(
            r"\b(hybrid|híbrido|híbrida)\b",
            text
        ):

            return WorkMode.HYBRID

        if re.search(
            r"\b(remote|remoto|teletrabajo)\b",
            text
        ):

            return WorkMode.REMOTE

        if re.search(
            r"\bon[\s-]*site\b"
            r"|\bpresencial\b",
            text
        ):

            return WorkMode.ON_SITE

        return WorkMode.UNKNOWN


    # ==============================================
    # PROCESAMIENTO DE LA DESCRIPCIÓN
    # ==============================================

    def extract_description(self, job: dict) -> str:

        parts = []

        description = (
            job.get("descriptionPlain")
            or job.get("openingPlain")
            or clean_html(
                job.get("description")
                or job.get("opening")
                or ""
            )
        )

        if description:

            parts.append(description)

        # Secciones adicionales: requisitos,
        # responsabilidades, competencias, etc.

        for section in job.get("lists") or []:

            heading = section.get("text") or ""

            content = clean_html(
                section.get("content") or ""
            )

            if heading:

                parts.append(heading)

            if content:

                parts.append(content)

        additional = (
            job.get("additionalPlain")
            or clean_html(
                job.get("additional") or ""
            )
        )

        if additional:

            parts.append(additional)

        return "\n\n".join(parts).strip()


    # ==============================================
    # NORMALIZACIÓN DE OFERTAS
    # ==============================================

    def normalize_offer(self, job: dict) -> JobOffer:

        title = job.get("text") or ""

        categories = job.get("categories") or {}

        primary_location = (
            categories.get("location") or ""
        )

        all_locations = (
            categories.get("allLocations") or []
        )

        locations = [
            primary_location,
            *all_locations
        ]

        locations = [
            location.strip()
            for location in locations
            if location and location.strip()
        ]

        # Elimina ubicaciones duplicadas,
        # conservando su orden.

        location = " | ".join(
            dict.fromkeys(locations)
        )

        commitment = (
            categories.get("commitment") or ""
        )

        workplace_type = (
            job.get("workplaceType") or ""
        )

        description = self.extract_description(job)

        job_id = job.get("id")

        if not job_id:

            raise ValueError(
                "Oferta de Lever sin identificador."
            )

        return JobOffer(
            source=self.name,

            source_id=(
                f"{self.region}:{self.site}:{job_id}"
            ),

            title=title,

            company=self.company,

            location=location,

            description=description,

            url=job.get("hostedUrl") or "",

            job_type=self.detect_job_type(
                title,
                commitment
            ),

            work_mode=self.detect_work_mode(
                workplace_type,
                location,
                commitment
            ),
        )


    # ==============================================
    # BÚSQUEDA DE OFERTAS
    # ==============================================

    async def search(
        self,
        keywords: str,
        location: str = "",
        limit: int = 20
    ) -> list[JobOffer]:

        self.validate_search(keywords, limit)

        logger.info(
            "Consultando Lever: %s (%s)",
            self.company,
            self.region
        )

        try:

            async with httpx.AsyncClient(
                timeout=20.0
            ) as client:

                response = await client.get(
                    self.api_url,
                    params={
                        "mode": "json"
                    }
                )

                response.raise_for_status()

                data = response.json()

        except httpx.HTTPStatusError as error:

            raise SourceError(
                f"Lever: {self.company}. "
                f"Error HTTP "
                f"{error.response.status_code}."
            ) from error

        except (httpx.HTTPError, ValueError) as error:

            raise SourceError(
                f"Error consultando Lever: "
                f"{self.company}. "
                f"{type(error).__name__}"
            ) from error

        if not isinstance(data, list):

            raise SourceError(
                "Respuesta inesperada de Lever."
            )

        offers = []

        query = keywords.strip().casefold()

        target_location = location.strip().casefold()

        for job in data:

            try:

                offer = self.normalize_offer(job)

            except (
                ValueError,
                TypeError,
                AttributeError
            ):

                logger.warning(
                    "Oferta inválida de %s. Ignorada.",
                    self.company
                )

                continue

            searchable_text = (
                f"{offer.title} "
                f"{offer.description}"
            ).casefold()

            if query not in searchable_text:

                continue

            if (
                target_location
                and target_location
                not in offer.location.casefold()
            ):

                continue

            offers.append(offer)

            if len(offers) >= limit:

                break

        logger.info(
            "Lever | %s | "
            "Consultadas: %d | Encontradas: %d",
            self.company,
            len(data),
            len(offers)
        )

        return offers
