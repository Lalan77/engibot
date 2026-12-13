from engibot.models import JobOffer, JobType
from engibot.profile import extract_profile, profile_to_keywords
from engibot.scoring import score_offer

CV_TEXT = """
Estudiante del Grado en Ingeniería de Computadores. Busco prácticas
en sistemas embebidos e IoT. Programación en C, Python y VHDL.
Proyectos con ESP32 y FreeRTOS. Inglés B2. Español nativo.
"""


def test_extracts_technologies_areas_and_languages():
    profile = extract_profile(CV_TEXT)
    assert {"C", "Python", "VHDL", "ESP32", "FreeRTOS"} <= set(
        profile.technologies
    )
    assert "embedded systems" in profile.areas
    assert "IoT" in profile.areas
    assert profile.languages["en"] == "B2"
    assert "es" in profile.languages


def test_seniority_and_internship():
    profile = extract_profile(CV_TEXT)
    assert profile.seniority == "student"
    assert profile.seeks_internship is True


def test_years_of_experience_make_experienced():
    profile = extract_profile(
        "Ingeniero con 5 años de experiencia en C y Linux."
    )
    assert profile.years_experience == 5
    assert profile.seniority == "experienced"


def test_contradiction_warning():
    profile = extract_profile(
        "Ingeniero con 6 años de experiencia. Busco prácticas."
    )
    assert profile.warnings


def test_missing_fields_reported():
    profile = extract_profile("Texto sin información útil alguna.")
    assert {"technologies", "areas", "languages", "seniority"} <= set(
        profile.missing
    )


def test_short_names_are_not_false_positives():
    profile = extract_profile("We can plan the cloud project.")
    assert "CAN" not in profile.technologies
    assert "C" not in profile.technologies


def test_keywords_have_required_shape_and_no_duplicates():
    keywords = profile_to_keywords(extract_profile(CV_TEXT))
    for key in (
        "search_queries", "preferred_areas", "preferred_technologies",
        "preferred_keywords", "excluded_keywords",
    ):
        assert isinstance(keywords[key], list)
    lowered = [q.lower() for q in keywords["search_queries"]]
    assert len(lowered) == len(set(lowered))
    assert "senior" in keywords["excluded_keywords"]


def test_profile_keywords_work_with_scoring():
    keywords = profile_to_keywords(extract_profile(CV_TEXT))
    preferences = {
        "locations": [], "allow_remote": True, "allow_hybrid": True,
        "allow_on_site": True, "preferred_job_types": ["internship"],
    }
    good = JobOffer(
        source="x", source_id="1", title="Embedded Systems Intern",
        company="A", url="https://e.com/1", job_type=JobType.INTERNSHIP,
        description="C and FreeRTOS on ESP32",
    )
    senior = JobOffer(
        source="x", source_id="2", title="Senior Embedded Engineer",
        company="A", url="https://e.com/2",
    )
    assert score_offer(good, preferences, keywords).score > 50
    assert score_offer(senior, preferences, keywords).excluded

def test_profile_roundtrip_through_dict():
    from engibot.profile import ProfessionalProfile

    profile = extract_profile(CV_TEXT)
    restored = ProfessionalProfile.from_dict(profile.to_dict())
    assert restored == profile
    data = profile.to_dict()
    data["campo_futuro"] = 1
    assert ProfessionalProfile.from_dict(data) == profile


def test_keywords_include_area_synonyms():
    keywords = profile_to_keywords(extract_profile(CV_TEXT))
    assert "embedded systems" in keywords["preferred_areas"]
    assert "firmware" in keywords["preferred_areas"]
    assert "embedded" in keywords["preferred_areas"]

def test_language_level_is_not_taken_from_the_next_language():
    profile = extract_profile("Español: nativo | Inglés: B1 | Vehículo propio.")
    assert profile.languages["es"] == "native"
    assert profile.languages["en"] == "B1"


def test_language_levels_in_other_formats():
    profile = extract_profile("Inglés (B2), Francés A1\nAlemán\nItalian: native")
    assert profile.languages["en"] == "B2"
    assert profile.languages["fr"] == "A1"
    assert profile.languages["de"] == ""
    assert profile.languages["it"] == "native"


def test_summary_shows_native_in_spanish():
    profile = extract_profile("Español: nativo | Inglés: B2")
    assert "es nativo" in profile.summary()
    assert "en B2" in profile.summary()


def test_language_without_separator_between_languages():
    profile = extract_profile("Inglés B2 Español nativo")
    assert profile.languages["en"] == "B2"
    assert profile.languages["es"] == "native"

SAMPLE_CV = """JUAN PÉREZ
PRÁCTICAS | SISTEMAS EMBEBIDOS · IoT
Madrid, España | 600 000 000 | juan@example.com
PERFIL PROFESIONAL
Estudiante de Ingeniería interesado en sistemas embebidos y firmware. Busco prácticas.
FORMACIÓN ACADÉMICA
Grado en Ingeniería de Computadores | UPM | Septiembre 2021 – Actualidad (en curso)
Bachillerato Tecnológico | Colegio X, Madrid | Finalizado en junio de 2021
COMPETENCIAS TÉCNICAS
Programación: C y Python. Experiencia con ESP32 y FreeRTOS.
PROYECTOS ACADÉMICOS
Sistema conectado con ESP32 | C, Wi-Fi y HTTP
Aplicación con conexión Wi-Fi.
EXPERIENCIA PROFESIONAL
Asistente de redes sociales | Empresa Y, Madrid | 2024–2025
Publiqué contenido en redes sociales.
Desarrollador de firmware | Empresa Z | 2022–2023
Firmware para microcontroladores en C.
CERTIFICACIONES
Curso de FreeRTOS
IDIOMAS
Español: nativo | Inglés: B2
"""


def sample_profile(**kwargs):
    return extract_profile(SAMPLE_CV, current_year=2026, **kwargs)


def test_sections_are_detected():
    from engibot.profile import load_catalog, split_sections

    sections = split_sections(SAMPLE_CV, load_catalog())
    assert set(sections) == {
        "headline", "profile", "education", "skills", "projects",
        "experience", "certifications", "languages",
    }
    assert "Programación" in sections["skills"]


def test_short_sentence_starting_with_a_heading_word_is_not_a_heading():
    from engibot.profile import load_catalog, split_sections

    text = "PERFIL PROFESIONAL\nHola\nCOMPETENCIAS\nExperiencia con ESP32\nC y Python"
    sections = split_sections(text, load_catalog())
    assert "Experiencia con ESP32" in sections["skills"]
    assert "experience" not in sections


def test_uppercase_heading_with_extra_words():
    from engibot.profile import load_catalog, split_sections

    text = "EXPERIENCIA PROFESIONAL Y VOLUNTARIADO\nAlgo | Org | 2020–2021"
    assert "experience" in split_sections(text, load_catalog())


def test_goal_education_and_location():
    profile = sample_profile()
    assert profile.seeking == ["internship"]
    assert profile.seeks_internship is True
    assert profile.location_hint == "Madrid, España"
    assert [e["level"] for e in profile.education] == ["degree", "secondary"]
    assert profile.education[0]["in_progress"] is True
    assert profile.education[1]["in_progress"] is False
    assert profile.seniority == "student"


def test_experience_years_only_count_technical_entries():
    profile = sample_profile()
    assert [e["technical"] for e in profile.experience] == [False, True]
    assert [e["years"] for e in profile.experience] == [1, 1]
    assert profile.years_experience == 1
    assert profile.provenance["years_experience"] == "inferred"


def test_projects_and_certifications():
    profile = sample_profile()
    assert [p["title"] for p in profile.projects] == [
        "Sistema conectado con ESP32"
    ]
    assert profile.certifications == ["Curso de FreeRTOS"]


def test_focus_areas_come_from_headline_and_profile():
    profile = sample_profile()
    assert "embedded systems" in profile.focus_areas
    assert "networks" not in profile.areas


def test_declared_years_are_explicit():
    profile = extract_profile("Ingeniero con 4 años de experiencia en C.")
    assert profile.years_experience == 4
    assert profile.provenance["years_experience"] == "explicit"


def test_job_seeker_and_both():
    job = extract_profile("PERFIL PROFESIONAL\nBusco empleo junior en robótica.")
    assert job.seeking == ["job"]
    both = extract_profile("PERFIL PROFESIONAL\nBusco prácticas o empleo junior.")
    assert both.seeking == ["internship", "job"]


def test_missing_opportunity_type_and_location():
    profile = extract_profile("Ingeniero que sabe C y Python en sistemas embebidos.")
    assert "opportunity_type" in profile.missing
    assert "location" in profile.missing


def test_preferences_from_profile():
    from engibot.profile import profile_to_preferences

    defaults = {"preferred_job_types": ["junior"], "locations": ["Sevilla"],
                "search_mode": "both"}
    prefs = profile_to_preferences(sample_profile(), defaults)
    assert prefs["preferred_job_types"] == ["internship"]
    assert prefs["search_mode"] == "internships"
    assert prefs["locations"] == ["Madrid"]
    assert defaults["locations"] == ["Sevilla"]

    job = profile_to_preferences(
        extract_profile("PERFIL PROFESIONAL\nBusco empleo junior."), defaults
    )
    assert job["search_mode"] == "jobs"
    assert job["preferred_job_types"] == ["junior", "full_time"]

    both = profile_to_preferences(
        extract_profile("PERFIL PROFESIONAL\nBusco prácticas o empleo."), defaults
    )
    assert both["search_mode"] == "both"


def test_keywords_have_focus_areas_and_internship_terms():
    keywords = profile_to_keywords(sample_profile())
    assert "embedded systems" in keywords["focus_areas"]
    assert "prácticas" in keywords["preferred_keywords"]
    assert keywords["search_queries"][0] == "embedded systems"


def test_period_and_education_helpers():
    from engibot.profile import education_level, period_of

    assert period_of("Septiembre 2021 – Actualidad", 2026) == (2021, 2026)
    assert period_of("2020-2022", 2026) == (2020, 2022)
    assert period_of("Finalizado en 2021", 2026) == (None, None)
    assert education_level("Máster en Robótica") == "master"
    assert education_level("Ciclo formativo en electrónica") == "vocational"


def test_non_engineering_titles_are_always_excluded():
    keywords = profile_to_keywords(sample_profile())
    assert "sales" in keywords["excluded_keywords"]
    experienced = profile_to_keywords(
        extract_profile("Ingeniero con 6 años de experiencia en C.")
    )
    assert "sales" in experienced["excluded_keywords"]
    assert "senior" not in experienced["excluded_keywords"]

def test_profile_keywords_include_the_technology_catalog():
    keywords = profile_to_keywords(sample_profile())
    assert "Python" in keywords["catalog_technologies"]


def test_strict_location_goes_to_preferences_only_with_a_city():
    from engibot.profile import profile_to_preferences

    profile = sample_profile()
    assert "strict" not in profile_to_preferences(profile, {})
    profile.strict_location = True
    assert profile_to_preferences(profile, {})["strict"] == ["location"]
    profile.location_hint = ""
    assert "strict" not in profile_to_preferences(profile, {})