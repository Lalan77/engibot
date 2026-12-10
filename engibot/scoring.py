import re
import unicodedata
from dataclasses import dataclass, field

from engibot.models import SEARCH_MODES, JobOffer, JobType, WorkMode


# ==================================================
# PESOS DE LA PUNTUACIÓN (suman 100)
# ==================================================

WEIGHT_AREAS = 30
WEIGHT_TECHNOLOGIES = 25
WEIGHT_JOB_TYPE = 10
WEIGHT_LEVEL_KEYWORDS = 10
WEIGHT_LOCATION = 25

AREAS_FOR_FULL_SCORE = 2
TECHNOLOGIES_FOR_FULL_SCORE = 3

# Tecnologías de hasta este tamaño se buscan respetando mayúsculas
# para evitar falsos positivos ("can", "pic", "arm", "c"...).
CASE_SENSITIVE_MAX_LENGTH = 3


# ==================================================
# RESULTADO
# ==================================================

@dataclass
class ScoreResult:
    """Resultado explicable de la puntuación de una oferta."""

    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    excluded: bool = False

    def explanation(self) -> str:
        """Devuelve la explicación en texto."""

        return "\n".join(f"• {reason}" for reason in self.reasons)


# ==================================================
# UTILIDADES DE TEXTO
# ==================================================

def normalize(text: str) -> str:
    """Pasa a minúsculas y elimina acentos."""

    decomposed = unicodedata.normalize("NFD", text.lower())

    return "".join(
        char for char in decomposed
        if unicodedata.category(char) != "Mn"
    )


def contains_term(text: str, term: str) -> bool:
    """Comprueba si el texto contiene el término completo.

    Los términos cortos distinguen mayúsculas; el resto no.
    """

    term = term.strip()

    if len(term) <= CASE_SENSITIVE_MAX_LENGTH:
        haystack, needle = text, term
    else:
        haystack, needle = normalize(text), normalize(term)

    pattern = r"(?<![\w+#])" + re.escape(needle) + r"(?![\w+#])"

    return re.search(pattern, haystack) is not None


def matching_terms(text: str, terms: list[str]) -> list[str]:
    """Devuelve los términos presentes en el texto."""

    return [term for term in terms if contains_term(text, term)]


# ==================================================
# PUNTUACIÓN
# ==================================================

def score_offer(
    offer: JobOffer,
    preferences: dict,
    keywords: dict,
) -> ScoreResult:
    """Calcula la compatibilidad (0-100) de una oferta."""

    result = ScoreResult()

    title = offer.title
    full_text = f"{offer.title}\n{offer.description}"

    # --- Exclusiones ---------------------------------
    excluded = matching_terms(
        full_text, keywords.get("excluded_keywords", [])
    )

    if excluded:
        result.excluded = True
        result.reasons.append(
            "Descartada por palabras excluidas: "
            + ", ".join(excluded)
        )
        return result

    total = 0.0

    # --- Áreas de interés ----------------------------
    areas = matching_terms(
        full_text, keywords.get("preferred_areas", [])
    )
    in_title = matching_terms(
        title, keywords.get("preferred_areas", [])
    )

    if in_title:
        total += WEIGHT_AREAS
        result.reasons.append(
            f"Área de interés en el título: {', '.join(in_title)}"
        )
    elif areas:
        total += WEIGHT_AREAS * min(
            len(areas), AREAS_FOR_FULL_SCORE
        ) / AREAS_FOR_FULL_SCORE
        result.reasons.append(
            f"Áreas de interés: {', '.join(areas)}"
        )

    # --- Tecnologías ---------------------------------
    searchable = f"{full_text}\n" + "\n".join(offer.technologies)
    technologies = matching_terms(
        searchable, keywords.get("preferred_technologies", [])
    )

    if technologies:
        total += WEIGHT_TECHNOLOGIES * min(
            len(technologies), TECHNOLOGIES_FOR_FULL_SCORE
        ) / TECHNOLOGIES_FOR_FULL_SCORE
        result.reasons.append(
            f"Tecnologías coincidentes: {', '.join(technologies)}"
        )

    # --- Tipo de empleo ------------------------------
    preferred_types = preferences.get("preferred_job_types", [])

    if offer.job_type.value in preferred_types:
        total += WEIGHT_JOB_TYPE
        result.reasons.append(
            f"Tipo de empleo deseado: {offer.job_type.value}"
        )
    elif offer.job_type == JobType.UNKNOWN:
        total += WEIGHT_JOB_TYPE / 2

    level = matching_terms(
        full_text, keywords.get("preferred_keywords", [])
    )

    if level:
        total += WEIGHT_LEVEL_KEYWORDS
        result.reasons.append(
            f"Nivel/tipo indicado: {', '.join(level)}"
        )

    # --- Ubicación y modalidad -----------------------
    location_points, location_reason = score_location(
        offer, preferences
    )
    total += location_points

    if location_reason:
        result.reasons.append(location_reason)

    result.score = round(min(total, 100.0), 1)

    if not result.reasons:
        result.reasons.append("Sin coincidencias con tu perfil.")

    return result


def score_location(
    offer: JobOffer, preferences: dict
) -> tuple[float, str]:
    """Puntúa ubicación y modalidad de trabajo."""

    allowed = {
        WorkMode.REMOTE: preferences.get("allow_remote", True),
        WorkMode.HYBRID: preferences.get("allow_hybrid", True),
        WorkMode.ON_SITE: preferences.get("allow_on_site", True),
    }

    if allowed.get(offer.work_mode) is False:
        return 0.0, f"Modalidad no deseada: {offer.work_mode.value}"

    if offer.work_mode == WorkMode.REMOTE:
        return WEIGHT_LOCATION, "Trabajo remoto"

    location = normalize(offer.location)

    if location:
        for place in preferences.get("locations", []):
            if normalize(place) in location:
                return WEIGHT_LOCATION, f"Ubicación deseada: {place}"

        return 0.0, f"Ubicación fuera de tus preferencias: {offer.location}"

    return WEIGHT_LOCATION * 0.4, "Ubicación no indicada"

# ==================================================
# MODO DE BÚSQUEDA (prácticas / trabajo / ambos)
# ==================================================

INTERNSHIP_TERMS = [
    "internship", "intern", "prácticas", "becario", "becaria", "beca",
]


def is_internship(offer: JobOffer) -> bool:
    """Indica si la oferta es de prácticas o beca."""

    return (
        offer.job_type == JobType.INTERNSHIP
        or bool(matching_terms(offer.title, INTERNSHIP_TERMS))
    )


def matches_mode(offer: JobOffer, mode: str) -> bool:
    """Comprueba si la oferta encaja en el modo de búsqueda."""

    if mode not in SEARCH_MODES:
        raise ValueError(f"Modo de búsqueda no válido: {mode}")

    if mode == "both":
        return True

    return is_internship(offer) == (mode == "internships")