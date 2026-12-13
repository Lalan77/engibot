from engibot.models import JobOffer, JobType, WorkMode
from engibot.scoring import contains_term, normalize, score_offer
import pytest

PREFERENCES = {
    "locations": ["Madrid"],
    "allow_remote": True,
    "allow_hybrid": True,
    "allow_on_site": False,
    "preferred_job_types": ["internship", "junior"],
}

KEYWORDS = {
    "preferred_areas": ["embedded systems", "firmware", "FPGA"],
    "preferred_technologies": ["C", "C++", "Python", "FreeRTOS", "CAN"],
    "preferred_keywords": ["prácticas", "junior"],
    "excluded_keywords": ["senior", "ventas"],
}


def make_offer(**kwargs) -> JobOffer:
    data = dict(
        source="lever",
        source_id="1",
        title="Engineer",
        company="Acme",
        url="https://example.com/1",
    )
    data.update(kwargs)
    return JobOffer(**data)


def test_normalize_removes_accents():
    assert normalize("Prácticas") == "practicas"


def test_short_terms_are_case_sensitive():
    assert contains_term("Experience with C and Python", "C")
    assert not contains_term("we can do it", "CAN")
    assert contains_term("CAN bus", "CAN")


def test_c_does_not_match_cpp_or_words():
    assert not contains_term("Experience with C++", "C")
    assert contains_term("Experience with C++", "C++")
    assert not contains_term("Cloud", "C")


def test_accent_insensitive_long_terms():
    assert contains_term("Prácticas en firmware", "practicas")


def test_perfect_offer_scores_100():
    offer = make_offer(
        title="Prácticas Embedded Systems: C, C++ y FreeRTOS",
        job_type=JobType.INTERNSHIP,
        work_mode=WorkMode.HYBRID,
        location="Madrid, Spain",
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert result.score == 100.0
    assert not result.excluded


def test_excluded_keyword_gives_zero():
    offer = make_offer(title="Senior Firmware Engineer")
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert result.score == 0
    assert result.excluded


def test_unrelated_offer_scores_zero():
    offer = make_offer(
        title="Accountant",
        description="Finance",
        work_mode=WorkMode.HYBRID,
        location="Berlin",
        job_type=JobType.FULL_TIME,
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert result.score == 0


def test_disallowed_work_mode_gives_no_location_points():
    offer = make_offer(
        title="Firmware Intern",
        job_type=JobType.INTERNSHIP,
        work_mode=WorkMode.ON_SITE,
        location="Madrid",
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert result.score == 45.0  # 35 área + 10 tipo, 0 ubicación
    assert "Modalidad no deseada" in result.explanation()


def test_remote_gets_full_location_points():
    offer = make_offer(work_mode=WorkMode.REMOTE, location="Anywhere")
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert "Trabajo remoto" in result.explanation()


def test_unknown_location_gets_partial_points():
    offer = make_offer(work_mode=WorkMode.UNKNOWN, location="")
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert "Ubicación no indicada" in result.explanation()


def test_technologies_use_offer_technologies_field():
    offer = make_offer(
        technologies=["Python", "FreeRTOS", "C++"],
        work_mode=WorkMode.UNKNOWN,
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert "Tecnologías coincidentes" in result.explanation()


def test_score_is_within_bounds():
    offer = make_offer(
        title="FPGA Firmware Embedded Systems Junior",
        description="prácticas junior C C++ Python FreeRTOS CAN",
        job_type=JobType.JUNIOR,
        work_mode=WorkMode.REMOTE,
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert 0 <= result.score <= 100

def test_mode_filter():
    from engibot.scoring import matches_mode

    intern = make_offer(title="Prácticas de firmware")
    typed = make_offer(title="Engineer", job_type=JobType.INTERNSHIP)
    job = make_offer(title="Firmware Engineer", job_type=JobType.JUNIOR)

    assert matches_mode(intern, "internships")
    assert matches_mode(typed, "internships")
    assert not matches_mode(job, "internships")
    assert matches_mode(job, "jobs")
    assert not matches_mode(intern, "jobs")
    assert matches_mode(intern, "both") and matches_mode(job, "both")


def test_mode_filter_invalid_mode():
    from engibot.scoring import matches_mode

    with pytest.raises(ValueError):
        matches_mode(make_offer(), "otro")


def test_area_only_in_description_is_capped_and_gated():
    offer = make_offer(description="firmware and FPGA projects")
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    # 10 (área en descripción) + 5 (tipo desconocido) + 10 (sin ubicación)
    assert result.score == 25.0
    assert "Poca relación temática" in result.explanation()


def test_technology_in_title_is_worth_more_than_in_description():
    in_title = make_offer(title="Python Engineer")
    in_desc = make_offer(title="Engineer", description="We use Python")
    assert (
        score_offer(in_title, PREFERENCES, KEYWORDS).score
        > score_offer(in_desc, PREFERENCES, KEYWORDS).score
    )


def test_excluded_keywords_only_apply_to_title():
    offer = make_offer(
        title="Firmware Engineer",
        description="You will work with senior engineers",
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert not result.excluded
    assert result.score > 0


def test_no_topic_caps_score_even_with_perfect_location_and_level():
    offer = make_offer(
        title="Junior Prácticas Role",
        job_type=JobType.INTERNSHIP,
        work_mode=WorkMode.REMOTE,
    )
    result = score_offer(offer, PREFERENCES, KEYWORDS)
    assert result.score == 40.0
    assert "Poca relación temática" in result.explanation()

def test_secondary_area_in_title_is_worth_less_than_focus_area():
    keywords = dict(KEYWORDS, focus_areas=["FPGA"])
    focus = score_offer(make_offer(title="FPGA Engineer"), PREFERENCES, keywords)
    secondary = score_offer(
        make_offer(title="Firmware Engineer"), PREFERENCES, keywords
    )
    assert focus.score - secondary.score == 15.0

# --- Filtro obligatorio, tecnologías que faltan y fiabilidad ---

STRICT = dict(PREFERENCES, strict=["location"])


def test_strict_location_excludes_offers_from_other_cities():
    offer = make_offer(
        title="Firmware Intern", job_type=JobType.INTERNSHIP,
        work_mode=WorkMode.HYBRID, location="Zurich",
    )
    assert score_offer(offer, PREFERENCES, KEYWORDS).excluded is False
    result = score_offer(offer, STRICT, KEYWORDS)
    assert result.excluded is True
    assert result.score == 0.0
    assert "ciudad es obligatoria" in result.explanation()


def test_strict_location_keeps_remote_matching_and_unknown_offers():
    base = dict(title="Firmware Intern", job_type=JobType.INTERNSHIP)
    remote = make_offer(work_mode=WorkMode.REMOTE, location="Zurich", **base)
    madrid = make_offer(work_mode=WorkMode.HYBRID, location="Madrid", **base)
    unknown = make_offer(work_mode=WorkMode.UNKNOWN, location="", **base)

    for offer in (remote, madrid, unknown):
        assert score_offer(offer, STRICT, KEYWORDS).excluded is False


def test_strict_does_not_exclude_for_other_zero_location_reasons():
    offer = make_offer(
        title="Firmware Intern", work_mode=WorkMode.ON_SITE,
        location="Madrid",
    )
    result = score_offer(offer, STRICT, KEYWORDS)
    assert result.excluded is False
    assert "Modalidad no deseada" in result.explanation()


def test_missing_technologies_are_listed_and_subtract_a_little():
    keywords = dict(KEYWORDS, catalog_technologies=[
        "C", "C++", "Python", "FreeRTOS", "CAN", "Rust", "Zephyr",
    ])
    offer = make_offer(
        title="Firmware Intern",
        description="Buscamos experiencia con Rust y Zephyr y también C.",
        work_mode=WorkMode.REMOTE,
    )
    plain = score_offer(offer, PREFERENCES, KEYWORDS)
    result = score_offer(offer, PREFERENCES, keywords)
    assert "Rust" in result.explanation()
    assert "Zephyr" in result.explanation()
    assert plain.score - result.score == 4.0


def test_missing_technologies_penalty_is_capped():
    keywords = dict(KEYWORDS, catalog_technologies=[
        "C", "Rust", "Zephyr", "Go", "Ada", "Lua",
    ])
    offer = make_offer(
        title="Firmware Intern",
        description="Rust, Zephyr, Go, Ada y Lua.",
        work_mode=WorkMode.REMOTE,
    )
    plain = score_offer(offer, PREFERENCES, KEYWORDS)
    result = score_offer(offer, PREFERENCES, keywords)
    assert plain.score - result.score == 6.0


def test_no_penalty_when_the_profile_has_no_technologies():
    keywords = dict(KEYWORDS, preferred_technologies=[],
                    catalog_technologies=["Rust"])
    offer = make_offer(title="Firmware Intern", description="Rust")
    assert "Piden tecnologías" not in score_offer(
        offer, PREFERENCES, keywords
    ).explanation()


def test_confidence_reflects_missing_offer_data():
    from engibot.scoring import data_confidence

    poor = make_offer()
    confidence, missing = data_confidence(poor)
    assert confidence == 0.0
    assert set(missing) == {
        "descripción", "ubicación", "tipo de empleo", "modalidad"
    }

    rich = make_offer(
        description="x" * 250, location="Madrid",
        job_type=JobType.INTERNSHIP, work_mode=WorkMode.HYBRID,
    )
    assert data_confidence(rich) == (1.0, [])
    assert "Fiabilidad" not in score_offer(
        rich, PREFERENCES, KEYWORDS
    ).explanation()
    assert "Fiabilidad de los datos: baja" in score_offer(
        poor, PREFERENCES, KEYWORDS
    ).explanation()


def test_confidence_does_not_change_the_score():
    base = dict(title="Firmware Intern", job_type=JobType.INTERNSHIP,
                work_mode=WorkMode.REMOTE, location="Madrid")
    short = score_offer(make_offer(**base), PREFERENCES, KEYWORDS)
    long = score_offer(
        make_offer(description="x" * 300, **base), PREFERENCES, KEYWORDS
    )
    assert short.score == long.score
    assert short.confidence < long.confidence

def test_remote_gives_most_location_points_and_city_gives_the_maximum():
    base = dict(title="Firmware Intern", job_type=JobType.INTERNSHIP)
    city = score_offer(
        make_offer(work_mode=WorkMode.HYBRID, location="Madrid", **base),
        PREFERENCES, KEYWORDS,
    )
    remote = score_offer(
        make_offer(work_mode=WorkMode.REMOTE, location="Remote - US", **base),
        PREFERENCES, KEYWORDS,
    )
    other = score_offer(
        make_offer(work_mode=WorkMode.HYBRID, location="Zurich", **base),
        PREFERENCES, KEYWORDS,
    )
    assert city.score - remote.score == 5.0
    assert remote.score - other.score == 20.0
    assert "Trabajo remoto" in remote.explanation()