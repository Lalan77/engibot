
import pytest

from engibot.preferences import (
    PreferencesError,
    load_preferences,
    load_keywords,
    load_json,
    validate_preferences,
    validate_keywords,
)


def test_load_preferences():

    preferences = load_preferences()

    assert isinstance(preferences, dict)
    assert "locations" in preferences
    assert "country" in preferences


def test_load_keywords():

    keywords = load_keywords()

    assert isinstance(keywords, dict)
    assert len(keywords["search_queries"]) > 0


def test_missing_preferences_field():

    preferences = load_preferences()

    del preferences["country"]

    with pytest.raises(PreferencesError):

        validate_preferences(preferences)


def test_invalid_result_limit():

    preferences = load_preferences()

    preferences["max_results_per_source"] = 0

    with pytest.raises(PreferencesError):

        validate_preferences(preferences)


def test_no_work_mode():

    preferences = load_preferences()

    preferences["allow_remote"] = False
    preferences["allow_hybrid"] = False
    preferences["allow_on_site"] = False

    with pytest.raises(PreferencesError):

        validate_preferences(preferences)


def test_invalid_boolean():

    preferences = load_preferences()

    preferences["allow_remote"] = "true"

    with pytest.raises(PreferencesError):

        validate_preferences(preferences)


def test_empty_search_queries():

    keywords = load_keywords()

    keywords["search_queries"] = []

    with pytest.raises(PreferencesError):

        validate_keywords(keywords)


def test_invalid_keywords():

    keywords = load_keywords()

    keywords["preferred_technologies"] = "FPGA"

    with pytest.raises(PreferencesError):

        validate_keywords(keywords)


def test_missing_file(tmp_path):

    file_path = tmp_path / "nonexistent.json"

    with pytest.raises(PreferencesError):

        load_json(file_path)


def test_invalid_json(tmp_path):

    file_path = tmp_path / "invalid.json"

    file_path.write_text(
        "{incorrect JSON}",
        encoding="utf-8"
    )

    with pytest.raises(PreferencesError):

        load_json(file_path)

def test_invalid_search_mode():

    preferences = load_preferences()

    preferences["search_mode"] = "otro"

    with pytest.raises(PreferencesError):

        validate_preferences(preferences)