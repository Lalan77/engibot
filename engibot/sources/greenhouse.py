
import logging
import re
import html

from html.parser import HTMLParser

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


logger = logging.getLogger(__name__)


# ==================================================
# CONVERSIÓN DE HTML A TEXTO
# ==================================================

class HTMLTextParser(HTMLParser):

    def __init__(self):

        super().__init__()

        self.parts = []


    def handle_data(self, data):

        self.parts.append(data)


    def get_text(self):

        return " ".join(self.parts)


def clean_html(content: str) -> str:
    """Convierte una descripción HTML en texto plano."""

    parser = HTMLTextParser()

    parser.feed(html.unescape(content))
    parser.close()

    text = parser.get_text()

    return re.sub(r"\s+", " ", text).strip()


# ==================================================
# CONECTOR GREENHOUSE
# ==================================================

class GreenhouseSource(JobSource):

    API_URL = (
        "https://boards-api.greenhouse.io"
        "/v1/boards/{board_token}/jobs"
    )


    def __init__(
        self,
        company: str,
        board_token: str
    ):

        self.company = company
        self.board_token = board_token


    @property
    def name(self) -> str:

        return "greenhouse"


    # ==============================================
    # CLASIFICACIÓN INICIAL
    # ==============================================

    def detect_job_type(self, title: str) -> JobType:

        text = title.lower()

        internship_pattern = (
            r"\b(intern|internship|prácticas|"
            r"becario|becaria|trainee)\b"
        )

        junior_pattern = (
            r"\b(junior|graduate|entry[\s-]level)\b"
        )

        if re.search(internship_pattern, text):

            return JobType.INTERNSHIP

        if re.search(junior_pattern, text):

            return JobType.JUNIOR

        return JobType.UNKNOWN


    def detect_work_mode(
        self,
        location: str
    ) -> WorkMode:

        text = location.lower()

        if re.search(
            r"\b(hybrid|híbrido|híbrida)\b", text
        ):

            return WorkMode.HYBRID

        if re.search(
            r"\b(remote|remoto|teletrabajo)\b"
            r"|home[\s-]*based",
            text
        ):

            return WorkMode.REMOTE

        if re.search(
            r"\bon[\s-]*site\b|\bpresencial\b",
            text
        ):

            return WorkMode.ON_SITE

        return WorkMode.UNKNOWN


    # ==============================================
    # NORMALIZACIÓN DE OFERTAS
    # ==============================================

    def normalize_offer(self, job: dict) -> JobOffer:

        title = job.get("title") or ""

        location_data = job.get("location") or {}

        location = location_data.get("name") or ""

        description = clean_html(
            job.get("content") or ""
        )

        job_id = job.get("id")

        if job_id is None:

            raise ValueError(
                "Oferta sin identificador."
            )

        return JobOffer(
            source=self.name,

            source_id=(
                f"{self.board_token}:{job_id}"
            ),

            title=title,

            company=self.company,

            location=location,

            description=description,

            url=job.get("absolute_url") or "",

            job_type=self.detect_job_type(title),

            work_mode=self.detect_work_mode(location),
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

        url = self.API_URL.format(
            board_token=self.board_token
        )

        logger.info(
            "Consultando Greenhouse: %s",
            self.company
        )

        try:

            async with httpx.AsyncClient(
                timeout=20.0
            ) as client:

                response = await client.get(
                    url,
                    params={
                        "content": "true"
                    }
                )

                response.raise_for_status()

                data = response.json()

        except httpx.HTTPStatusError as error:

            raise SourceError(
                f"Greenhouse: {self.company}. "
                f"Error HTTP {error.response.status_code}."
            ) from error

        except (httpx.HTTPError, ValueError) as error:

            raise SourceError(
                f"Error consultando Greenhouse: "
                f"{self.company}. "
                f"{type(error).__name__}"
            ) from error

        if (
            not isinstance(data, dict)
            or not isinstance(data.get("jobs"), list)
        ):

            raise SourceError(
                "Respuesta inesperada de Greenhouse."
            )

        jobs = data["jobs"]

        offers = []

        query = keywords.strip().casefold()

        target_location = location.strip().casefold()

        for job in jobs:

            try:

                offer = self.normalize_offer(job)

            except (ValueError, TypeError, AttributeError):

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
            "Greenhouse | %s | "
            "Consultadas: %d | Encontradas: %d",
            self.company,
            len(jobs),
            len(offers)
        )

        return offers
