
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from urllib.parse import urlsplit


# ==================================================
# TIPOS DE EMPLEO
# ==================================================

class JobType(str, Enum):
    """Tipos de empleo admitidos por EngiBot."""

    INTERNSHIP = "internship"
    JUNIOR = "junior"
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    TEMPORARY = "temporary"
    FREELANCE = "freelance"
    UNKNOWN = "unknown"

# ==================================================
# MODOS DE BÚSQUEDA
# ==================================================

SEARCH_MODES = ("internships", "jobs", "both")


# ==================================================
# MODALIDADES DE TRABAJO
# ==================================================

class WorkMode(str, Enum):
    """Modalidades de trabajo admitidas."""

    ON_SITE = "on_site"
    REMOTE = "remote"
    HYBRID = "hybrid"
    UNKNOWN = "unknown"


# ==================================================
# MODELO DE OFERTA DE EMPLEO
# ==================================================

@dataclass
class JobOffer:
    """Representación común de una oferta de empleo."""

    # Información obligatoria
    source: str
    source_id: str
    title: str
    company: str
    url: str

    # Información general
    location: str = ""
    description: str = ""

    # Clasificación
    job_type: JobType = JobType.UNKNOWN
    work_mode: WorkMode = WorkMode.UNKNOWN

    # Información salarial
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = None
    salary_period: str | None = None

    # Información temporal
    published_at: datetime | None = None

    discovered_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # Información obtenida por EngiBot
    technologies: list[str] = field(default_factory=list)
    score: float | None = None


    def __post_init__(self):
        """Normaliza y valida los datos iniciales."""

        self.source = self.source.strip().lower()
        self.source_id = self.source_id.strip()
        self.title = self.title.strip()
        self.company = self.company.strip()
        self.location = self.location.strip()
        self.description = self.description.strip()
        self.url = self.url.strip()

        self.validate()


    def validate(self):
        """Comprueba que los datos son válidos."""

        if not self.source:
            raise ValueError(
                "La fuente de la oferta no puede estar vacía."
            )

        if not self.source_id:
            raise ValueError(
                "El identificador de la oferta no puede estar vacío."
            )

        if not self.title:
            raise ValueError(
                "El título de la oferta no puede estar vacío."
            )

        parsed_url = urlsplit(self.url)

        if (
            parsed_url.scheme not in ("http", "https")
            or not parsed_url.hostname
        ):
            raise ValueError(
                "La URL de la oferta no es válida."
            )

        if self.salary_min is not None:

            if self.salary_min < 0:
                raise ValueError(
                    "El salario mínimo no puede ser negativo."
                )

        if self.salary_max is not None:

            if self.salary_max < 0:
                raise ValueError(
                    "El salario máximo no puede ser negativo."
                )

        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError(
                "El salario mínimo supera al máximo."
            )

        if self.score is not None:

            if not 0 <= self.score <= 100:
                raise ValueError(
                    "La puntuación debe estar entre 0 y 100."
                )


    @property
    def unique_id(self) -> str:
        """Genera un identificador estable para la oferta."""

        identifier = f"{self.source}:{self.source_id}"

        return sha256(
            identifier.encode("utf-8")
        ).hexdigest()


    def summary(self) -> str:
        """Devuelve un resumen de la oferta."""

        score_text = (
            f"{self.score:.1f}/100"
            if self.score is not None
            else "Pendiente"
        )

        return (
            f"Puesto: {self.title}\n"
            f"Empresa: {self.company or 'No indicada'}\n"
            f"Ubicación: {self.location or 'No indicada'}\n"
            f"Tipo de empleo: {self.job_type.value}\n"
            f"Modalidad: {self.work_mode.value}\n"
            f"Fuente: {self.source}\n"
            f"Compatibilidad: {score_text}\n"
            f"Enlace: {self.url}"
        )
