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