import re
import unicodedata
from dataclasses import dataclass, field

from engibot.models import SEARCH_MODES, JobOffer, JobType, WorkMode


# ==================================================
# PESOS DE LA PUNTUACIÓN (suman 100)
# ==================================================

WEIGHT_AREAS = 35
WEIGHT_AREAS_SECONDARY = 20
WEIGHT_TECHNOLOGIES = 20
WEIGHT_JOB_TYPE = 10
WEIGHT_LEVEL_KEYWORDS = 10
WEIGHT_LOCATION = 25

# Un área solo en la descripción suele ser texto genérico de la
# empresa: aporta poco y con tope.
WEIGHT_AREAS_DESCRIPTION_ONLY = 10
AREAS_DESCRIPTION_POINTS_EACH = 5

# Tecnologías: en el título valen más que las de la descripción,
# que suelen ser listas genéricas de la empresa.
TECH_POINTS_TITLE = 10
TECH_POINTS_DESCRIPTION = 3

# Tecnologías de hasta este tamaño se buscan respetando mayúsculas
# para evitar falsos positivos ("can", "pic", "arm", "c"...).
CASE_SENSITIVE_MAX_LENGTH = 3

LOCATION_MISMATCH = "Ubicación fuera de tus preferencias"

# Una oferta remota da casi todos los puntos de ubicación (no el máximo:
# ese es para tu ciudad). Las fuentes actuales tienen pocas ofertas en
# España, así que el trabajo remoto compensa esa limitación.
REMOTE_LOCATION_FACTOR = 0.8

# Tecnologías que la oferta pide y no figuran en tu perfil: restan poco
# (son una señal, no un veto) y con tope.
MISSING_TECH_PENALTY_EACH = 2
MISSING_TECH_PENALTY_MAX = 6

# Puerta de relevancia temática: ubicación, tipo y nivel no pueden
# compensar que la oferta no tenga relación con tus áreas/tecnologías.
MIN_TOPIC_POINTS = 15
MAX_SCORE_WITHOUT_TOPIC = 40


# ==================================================
# RESULTADO
# ==================================================

@dataclass
class ScoreResult:
    """Resultado explicable de la puntuación de una oferta."""

    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    excluded: bool = False
    gated: bool = False
    confidence: float = 1.0
    missing_data: list[str] = field(default_factory=list)

    def confidence_label(self) -> str:
        """Fiabilidad de los datos de la oferta, en palabras."""

        if self.confidence >= 0.75:
            return "alta"

        if self.confidence >= 0.5:
            return "media"

        return "baja"

    def explanation(self) -> str:
        """Devuelve la explicación en texto."""

        lines = [f"• {reason}" for reason in self.reasons]

        if self.missing_data:
            lines.append(
                f"• Fiabilidad de los datos: {self.confidence_label()} "
                f"(no indica: {', '.join(self.missing_data)})"
            )

        return "\n".join(lines)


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
# FIABILIDAD DE LOS DATOS
# ==================================================

MIN_USEFUL_DESCRIPTION = 200


def data_confidence(offer: JobOffer) -> tuple[float, list[str]]:
    """Mide cuánta información trae la oferta (no afecta a la nota).

    Una nota alta con pocos datos es menos de fiar que con muchos.
    """

    checks = {
        "descripción": len(offer.description.strip()) >= MIN_USEFUL_DESCRIPTION,
        "ubicación": bool(offer.location.strip()),
        "tipo de empleo": offer.job_type != JobType.UNKNOWN,
        "modalidad": offer.work_mode != WorkMode.UNKNOWN,
    }

    missing = [name for name, present in checks.items() if not present]

    return 1 - len(missing) / len(checks), missing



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

    result.confidence, result.missing_data = data_confidence(offer)

    title = offer.title
    full_text = f"{offer.title}\n{offer.description}"

    # --- Exclusiones (solo en el título) -------------
    excluded = matching_terms(
        title, keywords.get("excluded_keywords", [])
    )

    if excluded:
        result.excluded = True
        result.reasons.append(
            "Descartada por palabras excluidas en el título: "
            + ", ".join(excluded)
        )
        return result

    total = 0.0
    topic_points = 0.0

    # --- Áreas de interés ----------------------------
    areas = matching_terms(
        full_text, keywords.get("preferred_areas", [])
    )
    in_title = matching_terms(
        title, keywords.get("preferred_areas", [])
    )

    if in_title:
        # Si el perfil distingue áreas principales, una coincidencia solo
        # con un área secundaria vale menos.
        focus = keywords.get("focus_areas")
        is_focus = not focus or bool(matching_terms(title, focus))
        points = WEIGHT_AREAS if is_focus else WEIGHT_AREAS_SECONDARY
        total += points
        topic_points += points
        result.reasons.append(
            f"Área de interés en el título: {', '.join(in_title)}"
        )
    elif areas:
        points = min(
            len(areas) * AREAS_DESCRIPTION_POINTS_EACH,
            WEIGHT_AREAS_DESCRIPTION_ONLY,
        )
        total += points
        topic_points += points
        result.reasons.append(
            f"Áreas mencionadas en la descripción: {', '.join(areas)}"
        )

    # --- Tecnologías ---------------------------------
    tech_terms = keywords.get("preferred_technologies", [])
    searchable = f"{full_text}\n" + "\n".join(offer.technologies)
    technologies = matching_terms(searchable, tech_terms)
    tech_in_title = matching_terms(title, tech_terms)

    if technologies:
        in_description_only = len(technologies) - len(tech_in_title)
        points = min(
            WEIGHT_TECHNOLOGIES,
            TECH_POINTS_TITLE * len(tech_in_title)
            + TECH_POINTS_DESCRIPTION * in_description_only,
        )
        total += points
        topic_points += points
        result.reasons.append(
            f"Tecnologías coincidentes: {', '.join(technologies)}"
        )

    # --- Tecnologías pedidas que no figuran en tu perfil --
    known = keywords.get("catalog_technologies", [])

    if tech_terms and known:
        asked = matching_terms(searchable, known)
        missing = [
            t for t in asked
            if t.lower() not in (m.lower() for m in tech_terms)
        ]

        if missing:
            penalty = min(
                MISSING_TECH_PENALTY_EACH * len(missing),
                MISSING_TECH_PENALTY_MAX,
            )
            total -= penalty
            result.reasons.append(
                "Piden tecnologías que no figuran en tu CV: "
                + ", ".join(missing[:5])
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
        title, keywords.get("preferred_keywords", [])
    )

    if level:
        total += WEIGHT_LEVEL_KEYWORDS
        result.reasons.append(
            f"Nivel/tipo en el título: {', '.join(level)}"
        )

    # --- Ubicación y modalidad -----------------------
    location_points, location_reason = score_location(
        offer, preferences
    )
    total += location_points

    if location_reason:
        result.reasons.append(location_reason)

    
    # --- Filtro obligatorio de ubicación (modo estricto) --
    if (
        "location" in preferences.get("strict", [])
        and location_reason.startswith(LOCATION_MISMATCH)
    ):
        result.excluded = True
        result.score = 0.0
        result.reasons.append(
            "Descartada: la ciudad es obligatoria y esta oferta no encaja."
        )
        return result

    # --- Puerta de relevancia temática ---------------
    if topic_points < MIN_TOPIC_POINTS:
        total = min(total, MAX_SCORE_WITHOUT_TOPIC)
        result.gated = True
        result.reasons.append(
            "Poca relación temática con tu perfil."
        )

    result.score = round(max(min(total, 100.0), 0.0), 1)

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
        return WEIGHT_LOCATION * REMOTE_LOCATION_FACTOR, "Trabajo remoto"

    location = normalize(offer.location)

    if location:
        for place in preferences.get("locations", []):
            if normalize(place) in location:
                return WEIGHT_LOCATION, f"Ubicación deseada: {place}"

            return 0.0, f"{LOCATION_MISMATCH}: {offer.location}"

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