from engibot.profile import ProfessionalProfile, load_catalog
from engibot.questionnaire import (
    apply_to_profile,
    handle,
    render,
    sanitize_location,
    set_location_text,
    start_state,
)

CATALOG = load_catalog()


def press(state, *buttons):
    for button in buttons:
        state, action = handle(state, button, CATALOG)
    return state, action


def test_start_state_is_prefilled_from_the_profile():
    profile = ProfessionalProfile(
        seeking=["internship"], focus_areas=["FPGA"],
        location_hint="Madrid, España",
    )
    state = start_state(profile)
    assert state["seeking"] == ["internship"]
    assert state["areas"] == ["FPGA"]
    assert state["location"] == "Madrid"
    assert state["step"] == "seeking"


def test_full_flow_and_apply():
    state = start_state(ProfessionalProfile())
    state, _ = press(state, "q:s:b")
    assert state["seeking"] == ["internship", "job"]
    assert state["step"] == "areas"
    state, _ = press(state, "q:a:0", "q:a:1", "q:a:0", "q:n")
    assert state["areas"] == [list(CATALOG["areas"])[1]]
    assert state["step"] == "location"
    state, _ = press(state, "q:l:1")
    assert state["location"] == "Barcelona"
    assert state["step"] == "confirm"
    state, action = press(state, "q:ok")
    assert action == "save"

    profile = ProfessionalProfile(
        missing=["opportunity_type", "location", "technologies"]
    )
    profile = apply_to_profile(profile, state)
    assert profile.seeking == ["internship", "job"]
    assert profile.seeks_internship is True
    assert profile.location_hint == "Barcelona"
    assert profile.provenance["seeking"] == "confirmed"
    assert profile.missing == ["technologies"]


def test_back_skip_and_cancel():
    state = start_state(ProfessionalProfile())
    state, _ = press(state, "q:n")
    assert state["step"] == "areas"
    state, _ = press(state, "q:b")
    assert state["step"] == "seeking"
    state, _ = press(state, "q:b")
    assert state["step"] == "seeking"
    _, action = press(state, "q:x")
    assert action == "cancel"


def test_ok_is_ignored_before_the_confirm_step():
    state = start_state(ProfessionalProfile())
    _, action = press(state, "q:ok")
    assert action == "show"


def test_invalid_buttons_do_not_break_the_state():
    state = start_state(ProfessionalProfile())
    for data in ("q:s:zzz", "q:a:999", "q:a:x", "q:l:99", "q:", "q"):
        new, action = handle(state, data, CATALOG)
        assert action == "show"
        assert new["step"] == "seeking"


def test_free_text_location():
    state = start_state(ProfessionalProfile())
    state, _ = press(state, "q:n", "q:n", "q:lt")
    assert state["awaiting_text"] is True
    new = set_location_text(state, "  Sevilla ")
    assert new["location"] == "Sevilla"
    assert new["step"] == "confirm"
    assert set_location_text(state, "Calle 5 (bis)") is None
    assert set_location_text(state, "x" * 100) is None
    assert set_location_text(state, "   ") is None


def test_sanitize_location_accepts_accents():
    assert sanitize_location("Alcalá de Henares") == "Alcalá de Henares"
    assert sanitize_location("A Coruña") == "A Coruña"
    assert sanitize_location("Madrid; DROP") is None


def test_no_preference_clears_the_city():
    profile = ProfessionalProfile(location_hint="Madrid, España")
    state = start_state(profile)
    state, _ = press(state, "q:n", "q:n", "q:l:none")
    profile = apply_to_profile(profile, state)
    assert profile.location_hint == ""
    assert profile.provenance["location_hint"] == "unknown"


def test_render_every_step_fits_telegram_limits():
    state = start_state(ProfessionalProfile(location_hint="Madrid, España"))

    for step in ("seeking", "areas", "location", "confirm"):
        state["step"] = step
        text, rows = render(state, CATALOG)
        assert text
        for row in rows:
            for label, data in row:
                assert len(data.encode()) <= 64
                assert label


def test_render_marks_selected_options():
    state = start_state(ProfessionalProfile(seeking=["job"]))
    _, rows = render(state, CATALOG)
    assert any(label.startswith("✅ Empleo") for r in rows for label, _ in r)

def test_strict_location_toggle_and_apply():
    profile = ProfessionalProfile(location_hint="Madrid, España")
    state = start_state(profile)
    assert state["strict"] is False
    state, _ = press(state, "q:n", "q:n", "q:st")
    assert state["strict"] is True
    assert state["step"] == "location"
    state, _ = press(state, "q:n")
    text, _ = render(state, CATALOG)
    assert "(obligatoria)" in text
    profile = apply_to_profile(profile, state)
    assert profile.strict_location is True


def test_strict_is_dropped_without_a_city():
    profile = ProfessionalProfile()
    state = start_state(profile)
    state, _ = press(state, "q:n", "q:n", "q:st", "q:l:none")
    assert apply_to_profile(profile, state).strict_location is False