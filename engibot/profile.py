import re
from dataclasses import asdict, dataclass, field

from engibot.config import RESOURCE_DIR
from engibot.preferences import load_json
from engibot.scoring import contains_term, matching_terms, normalize


CATALOG_FILE = RESOURCE_DIR / "catalog.json"

LEVEL_PATTERN = r"\b([ABC][12])\b"

# "Nativo" equivale al nivel máximo posible (más allá de C2).
NATIVE_TERMS = ["nativo", "nativa", "native", "lengua materna", "mother tongue"]
NATIVE_LEVEL = "native"

# El nivel de un idioma se busca solo hasta el siguiente separador,
# para no atribuirle el nivel del idioma que viene después.
LEVEL_SEPARATORS = "|\n,;.·•/"

STUDENT_TERMS = [
    "estudiante", "student", "grado en", "bachelor", "degree",
    "máster en", "master in",
]

PRACTICE_TERMS = [
    "busco prácticas", "prácticas", "internship", "becario", "beca",
]

YEARS_PATTERN = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:años|año|years|year)\s+(?:de\s+|of\s+)?"
    r"(?:experiencia|experience)",
    re.IGNORECASE,
)


# ==================================================
# PERFIL
# ==================================================

@dataclass
class ProfessionalProfile:
    """Perfil profesional extraído de un currículum."""

    technologies: list[str] = field(default_factory=list)
    areas: list[str] = field(default_factory=list)
    languages: dict[str, str] = field(default_factory=dict)
    seniority: str = "unknown"   # student | junior | experienced | unknown
    years_experience: int | None = None
    seeks_internship: bool = False
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ProfessionalProfile":
        """Reconstruye un perfil guardado (ignora campos desconocidos)."""

        known = {f for f in cls.__dataclass_fields__}

        return cls(**{k: v for k, v in data.items() if k in known})

    def summary(self) -> str:
        """Resumen legible para el usuario."""

        def label(level: str) -> str:
            return "nativo" if level == NATIVE_LEVEL else level

        languages = ", ".join(
            f"{code} {label(level)}".strip()
            for code, level in self.languages.items()
        ) or "no detectados"

        years = (
            f"{self.years_experience} años"
            if self.years_experience is not None
            else "no indicada"
        )

        return (
            "🧾 PERFIL DETECTADO\n\n"
            f"Nivel: {self.seniority}\n"
            f"Experiencia declarada: {years}\n"
            f"Busca prácticas: {'sí' if self.seeks_internship else 'no'}\n"
            f"Áreas: {', '.join(self.areas) or 'no detectadas'}\n"
            f"Tecnologías: {', '.join(self.technologies) or 'no detectadas'}\n"
            f"Idiomas: {languages}"
        )


# ==================================================
# EXTRACCIÓN
# ==================================================

def load_catalog() -> dict:
    """Carga el catálogo de tecnologías, áreas e idiomas."""

    return load_json(CATALOG_FILE)


def cut_at_next_language(window: str, catalog: dict) -> str:
    """Corta el texto donde empieza el nombre de otro idioma."""

    normalized = normalize(window)
    cut = len(window)

    for names in catalog["languages"].values():

        for name in names:

            match = re.search(
                r"(?<!\w)" + re.escape(normalize(name)) + r"(?!\w)",
                normalized,
            )

            if match:
                cut = min(cut, match.start())

    return window[:cut]


def detect_languages(text: str, catalog: dict) -> dict[str, str]:
    """Detecta idiomas y su nivel (MCER o nativo)."""

    found: dict[str, str] = {}
    normalized = normalize(text)

    for code, names in catalog["languages"].items():

        for name in names:

            match = re.search(
                r"(?<!\w)" + re.escape(normalize(name)) + r"(?!\w)",
                normalized,
            )

            if not match:
                continue

            window = text[match.end(): match.end() + 40]

            for separator in LEVEL_SEPARATORS:
                window = window.split(separator)[0]

            window = cut_at_next_language(window, catalog)

            if matching_terms(window, NATIVE_TERMS):
                found[code] = NATIVE_LEVEL
                break

            level = re.search(LEVEL_PATTERN, window)
            found[code] = level.group(1) if level else ""
            break

    return found


def extract_profile(
    text: str, catalog: dict | None = None
) -> ProfessionalProfile:
    """Construye un perfil a partir del texto de un CV."""

    catalog = catalog or load_catalog()
    profile = ProfessionalProfile()

    profile.technologies = matching_terms(text, catalog["technologies"])

    normalized = normalize(text)

    profile.areas = [
        area for area, synonyms in catalog["areas"].items()
        if any(contains_term(normalized, normalize(s)) for s in synonyms)
    ]

    profile.languages = detect_languages(text, catalog)

    years = [int(m.group(1)) for m in YEARS_PATTERN.finditer(text)]
    profile.years_experience = max(years) if years else None

    profile.seeks_internship = bool(matching_terms(text, PRACTICE_TERMS))

    is_student = bool(matching_terms(text, STUDENT_TERMS))

    if profile.years_experience is not None and profile.years_experience >= 3:
        profile.seniority = "experienced"
    elif is_student:
        profile.seniority = "student"
    elif profile.years_experience is not None:
        profile.seniority = "junior"

    # --- Información que falta (alimenta el cuestionario) ---
    if not profile.technologies:
        profile.missing.append("technologies")

    if not profile.areas:
        profile.missing.append("areas")

    if not profile.languages:
        profile.missing.append("languages")

    if profile.seniority == "unknown":
        profile.missing.append("seniority")

    # --- Contradicciones ---
    if profile.seniority == "experienced" and profile.seeks_internship:
        profile.warnings.append(
            "Indicas mucha experiencia pero buscas prácticas."
        )

    return profile


# ==================================================
# CONVERSIÓN A PALABRAS CLAVE (compatible con scoring)
# ==================================================

def profile_to_keywords(
    profile: ProfessionalProfile, catalog: dict | None = None
) -> dict:
    """Genera un diccionario con el formato de keywords.json.

    Las áreas se amplían con sus sinónimos del catálogo para no perder
    ofertas que usan otra palabra ("embedded", "firmware"...).
    """

    catalog = catalog or load_catalog()

    candidates = list(profile.areas[:5]) + [
        tech for tech in profile.technologies if len(tech) > 3
    ][:4]

    queries = []

    for query in candidates:

        if query.lower() not in (q.lower() for q in queries):
            queries.append(query)

    level_keywords = {
        "student": ["internship", "prácticas", "becario", "junior", "graduate"],
        "junior": ["junior", "graduate", "entry level"],
        "experienced": [],
        "unknown": [],
    }[profile.seniority]

    excluded = (
        ["senior", "lead", "principal", "director", "manager"]
        if profile.seniority in ("student", "junior")
        else []
    )

    areas = []

    for area in profile.areas:

        for term in [area, *catalog["areas"].get(area, [])]:

            if term.lower() not in (a.lower() for a in areas):
                areas.append(term)

    return {
        "search_queries": queries or ["engineer"],
        "preferred_areas": areas,
        "preferred_technologies": list(profile.technologies),
        "preferred_keywords": level_keywords,
        "excluded_keywords": excluded,
    }