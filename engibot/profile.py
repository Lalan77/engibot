import re
from dataclasses import asdict, dataclass, field
from datetime import date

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

# Qué busca el usuario (solo se mira la cabecera y el perfil).
INTERNSHIP_TERMS = [
    "prácticas", "practicas", "internship", "becario", "beca",
]
JOB_TERMS = [
    "busco empleo", "busco trabajo", "empleo", "puesto", "junior",
    "graduate", "entry level",
]

YEARS_PATTERN = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:años|año|years|year)\s+(?:de\s+|del\s+|of\s+)?"
    r"(?:experiencia|experience)",
    re.IGNORECASE,
)

PERIOD_PATTERN = re.compile(
    r"((?:19|20)\d{2})\s*[–—-]\s*"
    r"((?:19|20)\d{2}|actualidad|presente|present|current|ahora)",
    re.IGNORECASE,
)

ONGOING_TERMS = ["actualidad", "en curso", "present", "current", "cursando"]

# Dónde aparece un área en el CV importa: lo que el usuario escribe en
# su cabecera y en su perfil es su objetivo declarado.
SECTION_WEIGHTS = {
    "headline": 3, "profile": 3, "skills": 2, "projects": 2,
    "experience": 1, "education": 1, "certifications": 1,
    "languages": 0, "other": 1,
}
FOCUS_SECTIONS = ("headline", "profile")

# Ofertas que no son de ingeniería, aunque nombren tus tecnologías.
NON_ENGINEERING_TERMS = ["sales", "marketing", "recruiter", "recruiting"]

EDUCATION_LEVELS = [
    ("doctorate", ["doctorado", "phd", "doctorate"]),
    ("master", ["máster", "master"]),
    ("degree", ["grado", "ingeniería", "ingenieria", "bachelor", "licenciatura"]),
    ("vocational", ["ciclo formativo", "formación profesional", "fp "]),
    ("secondary", ["bachillerato", "secundaria", "high school"]),
]


# ==================================================
# PERFIL
# ==================================================

@dataclass
class ProfessionalProfile:
    """Perfil profesional extraído de un currículum."""

    technologies: list[str] = field(default_factory=list)
    areas: list[str] = field(default_factory=list)
    focus_areas: list[str] = field(default_factory=list)
    languages: dict[str, str] = field(default_factory=dict)
    seniority: str = "unknown"   # student | junior | experienced | unknown
    years_experience: int | None = None
    seeks_internship: bool = False
    seeking: list[str] = field(default_factory=list)   # internship | job
    education: list[dict] = field(default_factory=list)
    experience: list[dict] = field(default_factory=list)
    projects: list[dict] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)
    location_hint: str = ""
    strict_location: bool = False
    provenance: dict[str, str] = field(default_factory=dict)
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

        seeking = {
            "internship": "prácticas/becas", "job": "empleo",
        }
        goal = " y ".join(seeking[s] for s in self.seeking) or "no detectado"

        education = "; ".join(
            f"{e['title']}{' (en curso)' if e['in_progress'] else ''}"
            for e in self.education[:2]
        ) or "no detectada"

        technical = sum(1 for e in self.experience if e["technical"])

        others = [a for a in self.areas if a not in self.focus_areas]

        lines = [
            "🧾 PERFIL DETECTADO\n",
            f"Busca: {goal}",
            f"Nivel: {self.seniority}",
            f"Formación: {education}",
            f"Áreas principales: {', '.join(self.focus_areas) or 'no detectadas'}",
        ]

        if others:
            lines.append(f"Otras áreas: {', '.join(others)}")

        lines += [
            f"Tecnologías: {', '.join(self.technologies) or 'no detectadas'}",
            f"Proyectos: {len(self.projects)} | "
            f"Experiencia técnica: {technical} de {len(self.experience)}",
            f"Idiomas: {languages}",
        ]

        if self.location_hint:
            lines.append(f"Ubicación (inferida): {self.location_hint}")

        return "\n".join(lines)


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


# ==================================================
# SECCIONES Y ENTRADAS
# ==================================================

def split_sections(text: str, catalog: dict) -> dict[str, str]:
    """Divide el CV en secciones.

    Una línea es un título si coincide con un título conocido, o si está
    en mayúsculas y empieza por uno. Lo anterior al primer título es la
    cabecera ("headline").
    """

    names = {
        normalize(synonym): key
        for key, synonyms in catalog["sections"].items()
        for synonym in synonyms
    }

    sections: dict[str, list[str]] = {"headline": []}
    current = "headline"

    for line in text.splitlines():

        stripped = line.strip()
        clean = normalize(stripped).rstrip(":").strip()
        key = None

        if clean in names:
            key = names[clean]

        elif stripped.isupper() and len(stripped) <= 60:

            for name, section in names.items():

                if clean.startswith(name + " "):
                    key = section
                    break

        if key is not None:
            current = key
            sections.setdefault(current, [])
            continue

        sections.setdefault(current, []).append(stripped)

    return {k: "\n".join(v).strip() for k, v in sections.items() if v}


def parse_entries(section_text: str) -> list[dict]:
    """Extrae las entradas "Título | detalle | periodo" de una sección."""

    entries: list[dict] = []

    for line in section_text.splitlines():

        if " | " in line:
            parts = [p.strip() for p in line.split("|")]
            entries.append({
                "title": parts[0],
                "detail": " | ".join(parts[1:]),
                "header": line,
                "body": [],
            })

        elif entries and line:
            entries[-1]["body"].append(line)
            entries[-1]["header"] += " " + line

    return entries


def period_of(text: str, current_year: int) -> tuple[int | None, int | None]:
    """Devuelve (año inicio, año fin) si el texto contiene un periodo."""

    match = PERIOD_PATTERN.search(text)

    if not match:
        return None, None

    start = int(match.group(1))
    end_text = match.group(2).lower()
    end = int(end_text) if end_text.isdigit() else current_year

    return start, end


def education_level(text: str) -> str:
    """Nivel educativo más alto mencionado en un texto."""

    normalized = normalize(text) + " "

    for level, terms in EDUCATION_LEVELS:

        if any(normalize(term) in normalized for term in terms):
            return level

    return "other"


def extract_profile(
    text: str,
    catalog: dict | None = None,
    current_year: int | None = None,
) -> ProfessionalProfile:
    """Construye un perfil a partir del texto de un CV."""

    catalog = catalog or load_catalog()
    current_year = current_year or date.today().year
    profile = ProfessionalProfile()

    sections = split_sections(text, catalog)

    # --- Tecnologías e idiomas (sobre todo el texto) ---
    profile.technologies = matching_terms(text, catalog["technologies"])
    profile.languages = detect_languages(text, catalog)

    # --- Áreas, ponderadas por la sección donde aparecen ---
    weights: dict[str, int] = {}
    in_focus: set[str] = set()

    for area, synonyms in catalog["areas"].items():

        for section, content in sections.items():

            section_text = normalize(content)

            if any(
                contains_term(section_text, normalize(s)) for s in synonyms
            ):
                weights[area] = weights.get(area, 0) + SECTION_WEIGHTS.get(
                    section, SECTION_WEIGHTS["other"]
                )

                if section in FOCUS_SECTIONS:
                    in_focus.add(area)

    profile.areas = sorted(weights, key=lambda a: (-weights[a], a))
    profile.focus_areas = [a for a in profile.areas if a in in_focus]

    if not profile.focus_areas:
        profile.focus_areas = profile.areas[:2]

    # --- Qué busca (cabecera y perfil) ---
    declared = (
        sections.get("headline", "") + "\n" + sections.get("profile", "")
    )

    if matching_terms(declared, INTERNSHIP_TERMS):
        profile.seeking.append("internship")

    if matching_terms(declared, JOB_TERMS):
        profile.seeking.append("job")

    profile.seeks_internship = "internship" in profile.seeking

    # --- Formación ---
    for entry in parse_entries(sections.get("education", "")):

        profile.education.append({
            "title": entry["title"],
            "institution": entry["detail"].split(" | ")[0],
            "level": education_level(entry["title"]),
            "in_progress": bool(
                matching_terms(entry["header"], ONGOING_TERMS)
            ),
        })

    # --- Experiencia (con su duración aproximada) ---
    terms = catalog["technologies"] + [
        s for syn in catalog["areas"].values() for s in syn
    ]

    technical_years = 0

    for entry in parse_entries(sections.get("experience", "")):

        start, end = period_of(entry["header"], current_year)
        years = max(end - start, 0) if start is not None else 0
        technical = bool(matching_terms(
            entry["title"] + " " + " ".join(entry["body"]), terms
        ))

        if technical:
            technical_years += years

        profile.experience.append({
            "title": entry["title"],
            "detail": entry["detail"].split(" | ")[0],
            "years": years,
            "technical": technical,
        })

    # --- Proyectos y certificaciones ---
    profile.projects = [
        {"title": e["title"], "detail": e["detail"]}
        for e in parse_entries(sections.get("projects", ""))
    ]

    profile.certifications = [
        line.lstrip("-•· ").strip()
        for line in sections.get("certifications", "").splitlines()
        if line.strip()
    ][:10]

    # --- Años de experiencia: declarados o calculados ---
    declared_years = [int(m.group(1)) for m in YEARS_PATTERN.finditer(text)]

    if declared_years:
        profile.years_experience = max(declared_years)
        profile.provenance["years_experience"] = "explicit"

    elif profile.experience:
        profile.years_experience = technical_years
        profile.provenance["years_experience"] = "inferred"

    # --- Nivel profesional ---
    studying = any(
        e["in_progress"] and e["level"] in ("degree", "master", "doctorate")
        for e in profile.education
    ) or bool(matching_terms(text, STUDENT_TERMS))

    if profile.years_experience is not None and profile.years_experience >= 3:
        profile.seniority = "experienced"
    elif studying:
        profile.seniority = "student"
    elif profile.years_experience is not None:
        profile.seniority = "junior"

    # --- Ubicación (primera línea de la cabecera con país) ---
    for line in sections.get("headline", "").splitlines():

        if re.search(r"(?i)\b(españa|spain)\b", line):
            profile.location_hint = line.split("|")[0].strip()
            break

    # --- Procedencia de los datos ---
    profile.provenance.update({
        "technologies": "explicit",
        "areas": "explicit",
        "languages": "explicit",
        "seniority": "inferred",
        "seeking": "explicit" if profile.seeking else "unknown",
        "location_hint": "inferred" if profile.location_hint else "unknown",
    })

    # --- Información que falta (alimenta el cuestionario) ---
    for name, value in (
        ("technologies", profile.technologies),
        ("areas", profile.areas),
        ("languages", profile.languages),
        ("opportunity_type", profile.seeking),
        ("location", profile.location_hint),
    ):
        if not value:
            profile.missing.append(name)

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

def expand_areas(areas: list[str], catalog: dict) -> list[str]:
    """Añade a cada área sus sinónimos del catálogo, sin duplicados."""

    terms: list[str] = []

    for area in areas:

        for term in [area, *catalog["areas"].get(area, [])]:

            if term.lower() not in (t.lower() for t in terms):
                terms.append(term)

    return terms


def profile_to_keywords(
    profile: ProfessionalProfile, catalog: dict | None = None
) -> dict:
    """Genera un diccionario con el formato de keywords.json.

    Las áreas principales (las de la cabecera y el perfil del CV) van
    primero y puntúan más; el resto de áreas son secundarias.
    """

    catalog = catalog or load_catalog()

    candidates = list(profile.focus_areas[:3]) + [
        area for area in profile.areas if area not in profile.focus_areas
    ][:2] + [
        tech for tech in profile.technologies if len(tech) > 3
    ][:4]

    queries: list[str] = []

    for query in candidates:

        if query.lower() not in (q.lower() for q in queries):
            queries.append(query)

    if "internship" in profile.seeking:
        level_keywords = [
            "internship", "intern", "prácticas", "becario", "beca",
        ]
    elif "job" in profile.seeking or profile.seniority == "junior":
        level_keywords = ["junior", "graduate", "entry level"]
    elif profile.seniority == "student":
        level_keywords = [
            "internship", "prácticas", "becario", "junior", "graduate",
        ]
    else:
        level_keywords = []

    excluded = list(NON_ENGINEERING_TERMS)

    if profile.seniority in ("student", "junior"):
        excluded += ["senior", "lead", "principal", "director", "manager"]

    return {
        "search_queries": queries or ["engineer"],
        "preferred_areas": expand_areas(profile.areas, catalog),
        "focus_areas": expand_areas(profile.focus_areas, catalog),
        "preferred_technologies": list(profile.technologies),
        "catalog_technologies": list(catalog["technologies"]),
        "preferred_keywords": level_keywords,
        "excluded_keywords": excluded,
    }


def profile_to_preferences(
    profile: ProfessionalProfile, defaults: dict
) -> dict:
    """Ajusta las preferencias por defecto con lo que dice el CV."""

    preferences = dict(defaults)

    types = []

    if "internship" in profile.seeking:
        types.append("internship")

    if "job" in profile.seeking:
        types += ["junior", "full_time"]

    if types:
        preferences["preferred_job_types"] = types

    if len(profile.seeking) == 1:
        preferences["search_mode"] = (
            "internships" if profile.seeking[0] == "internship" else "jobs"
        )

    city = profile.location_hint.split(",")[0].strip()

    if city:
        preferences["locations"] = [city]

        if profile.strict_location:
            preferences["strict"] = ["location"]

    return preferences