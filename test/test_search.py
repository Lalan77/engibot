import asyncio

import pytest

from engibot.database import Database
from engibot.models import JobOffer, JobType
from engibot.preferences import PreferencesError
from engibot.search import (
    build_sources,
    collect_offers,
    run_cycle,
    select_for_user,
    prepare_batches,
    count_pending,
    keywords_for_user,
)
from engibot.sources.base import JobSource, SourceError

PREFERENCES = {
    "locations": ["Madrid"],
    "allow_remote": True,
    "allow_hybrid": True,
    "allow_on_site": True,
    "preferred_job_types": ["internship"],
    "max_results_per_source": 10,
}

KEYWORDS = {
    "search_queries": ["firmware", "fpga"],
    "preferred_areas": ["firmware"],
    "preferred_technologies": [],
    "preferred_keywords": [],
    "excluded_keywords": [],
}


def make_offer(source_id, title="Firmware Intern", **kwargs):
    return JobOffer(
        source="fake",
        source_id=source_id,
        title=title,
        company="Acme",
        url=f"https://example.com/{source_id}",
        **kwargs,
    )


class FakeSource(JobSource):
    company = "Fake Co"

    def __init__(self, offers=None, fail=False):
        self._offers = offers or []
        self._fail = fail

    @property
    def name(self):
        return "fake"

    async def search(self, keywords, location="", limit=20):
        if self._fail:
            raise SourceError("boom")
        return list(self._offers)


@pytest.fixture
def db():
    with Database(":memory:") as database:
        yield database


def test_collect_deduplicates_across_queries(db):
    source = FakeSource([make_offer("1"), make_offer("2")])
    offers = asyncio.run(
        collect_offers(db, [source], ["firmware", "fpga"], 10)
    )
    assert len(offers) == 2
    assert db.stats()["runs"] == 2


def test_failing_source_is_logged_and_skipped(db):
    sources = [FakeSource(fail=True), FakeSource([make_offer("1")])]
    offers = asyncio.run(collect_offers(db, sources, ["firmware"], 10))
    assert len(offers) == 1
    assert db.stats()["errors"] == 1


def test_run_cycle_scores_and_returns_only_new(db):
    source = FakeSource([make_offer("1", job_type=JobType.INTERNSHIP)])
    first = asyncio.run(run_cycle(db, [source], PREFERENCES, KEYWORDS))
    second = asyncio.run(run_cycle(db, [source], PREFERENCES, KEYWORDS))
    assert len(first) == 1
    assert first[0].score is not None and first[0].score > 0
    assert second == []
    assert db.count_offers() == 1


def test_select_for_user_filters_mode_score_and_limit():
    intern = make_offer("1", job_type=JobType.INTERNSHIP)
    intern.score = 90
    job = make_offer("2", "Firmware Engineer", job_type=JobType.JUNIOR)
    job.score = 80
    low = make_offer("3", job_type=JobType.INTERNSHIP)
    low.score = 10
    offers = [low, job, intern]

    assert select_for_user(offers, "both", 70, 10) == [intern, job]
    assert select_for_user(offers, "internships", 70, 10) == [intern]
    assert select_for_user(offers, "jobs", 70, 10) == [job]
    assert select_for_user(offers, "both", 70, 1) == [intern]


def test_build_sources_only_enabled():
    companies = {
        "greenhouse": [
            {"name": "A", "board_token": "a", "enabled": True},
            {"name": "B", "board_token": "b", "enabled": False},
        ],
        "lever": [{"name": "C", "site": "c", "region": "global"}],
    }
    assert len(build_sources(companies)) == 2


def test_build_sources_none_enabled():
    with pytest.raises(PreferencesError):
        build_sources({"greenhouse": [], "lever": []})


def _scored(source_id, score, **kwargs):
    offer = make_offer(source_id, **kwargs)
    offer.score = score
    return offer


def test_unseen_excludes_sent_and_feedback(db):
    a, b, c = _scored("1", 90), _scored("2", 80), _scored("3", 75)
    low = _scored("4", 10)
    db.save_offers([a, b, c, low])
    db.mark_sent(1, a.unique_id)
    db.set_feedback(1, b.unique_id, "saved")
    ids = [o.source_id for o in db.list_unseen(1, 70)]
    assert ids == ["3"]
    assert len(db.list_unseen(2, 70)) == 3


def _relevant(source_id):
    """Oferta que el scoring puntúa con 55 (área en título + prácticas)."""

    return make_offer(source_id, job_type=JobType.INTERNSHIP)


def test_prepare_batches_skips_search_when_backlog_is_enough(db):
    db.save_offers([_relevant(str(i)) for i in range(12)])
    source = FakeSource([make_offer("new")])
    searched, batches = asyncio.run(
        prepare_batches(db, [source], PREFERENCES, KEYWORDS, [1], 50, 10)
    )
    assert searched is None
    assert len(batches[1]) == 10
    assert db.count_offers() == 12


def test_prepare_batches_searches_when_backlog_is_short(db):
    db.save_offers([_scored(str(i), 90 - i) for i in range(3)])
    source = FakeSource([make_offer("new", job_type=JobType.INTERNSHIP)])
    searched, batches = asyncio.run(
        prepare_batches(db, [source], PREFERENCES, KEYWORDS, [1], 0, 10)
    )
    assert searched == 1
    assert len(batches[1]) == 4


def test_backlog_drains_across_cycles(db):
    db.save_offers([_relevant(str(i)) for i in range(15)])
    source = FakeSource([])
    _, first = asyncio.run(
        prepare_batches(db, [source], PREFERENCES, KEYWORDS, [1], 50, 10)
    )
    for offer in first[1]:
        db.mark_sent(1, offer.unique_id)
    _, second = asyncio.run(
        prepare_batches(db, [source], PREFERENCES, KEYWORDS, [1], 50, 10)
    )
    assert len(first[1]) == 10
    assert len(second[1]) == 5
    assert not {o.unique_id for o in first[1]} & {
        o.unique_id for o in second[1]
    }

ROBOTICS_PROFILE = {
    "technologies": [],
    "areas": ["robotics"],
    "languages": {},
    "seniority": "student",
    "years_experience": None,
    "seeks_internship": True,
    "missing": [],
    "warnings": [],
}


def test_keywords_for_user_uses_profile_or_default(db):
    assert keywords_for_user(db, 1, KEYWORDS) is KEYWORDS
    db.save_profile(1, ROBOTICS_PROFILE)
    keywords = keywords_for_user(db, 1, KEYWORDS)
    assert "robotics" in keywords["preferred_areas"]
    assert "senior" in keywords["excluded_keywords"]


def test_each_user_is_scored_with_their_own_profile(db):
    firmware = make_offer("1", "Firmware Intern", job_type=JobType.INTERNSHIP)
    robots = make_offer("2", "Robotics Intern", job_type=JobType.INTERNSHIP)
    db.save_offers([firmware, robots])
    db.save_profile(2, ROBOTICS_PROFILE)

    _, batches = asyncio.run(
        prepare_batches(db, [FakeSource([])], PREFERENCES, KEYWORDS,
                        [1, 2], 50, 10)
    )

    assert [o.source_id for o in batches[1]] == ["1"]
    assert [o.source_id for o in batches[2]] == ["2"]


def test_queries_of_all_users_are_merged(db):
    seen = []

    class SpySource(FakeSource):
        async def search(self, keywords, location="", limit=20):
            seen.append(keywords)
            return []

    db.save_profile(2, ROBOTICS_PROFILE)
    asyncio.run(
        prepare_batches(db, [SpySource()], PREFERENCES, KEYWORDS,
                        [1, 2], 50, 10)
    )
    assert "firmware" in seen
    assert "robotics" in seen


def test_count_pending_uses_user_profile(db):
    db.save_offers([
        make_offer("1", "Robotics Intern", job_type=JobType.INTERNSHIP)
    ])
    assert count_pending(db, [1], PREFERENCES, KEYWORDS, 50) == 0
    db.save_profile(1, ROBOTICS_PROFILE)
    assert count_pending(db, [1], PREFERENCES, KEYWORDS, 50) == 1


def test_profile_sets_default_mode_and_job_types(db):
    from engibot.search import preferences_for_user

    assert preferences_for_user(db, 1, PREFERENCES) is PREFERENCES
    profile = dict(ROBOTICS_PROFILE, seeking=["internship"],
                   location_hint="Madrid, España")
    db.save_profile(1, profile)
    prefs = preferences_for_user(db, 1, PREFERENCES)
    assert prefs["search_mode"] == "internships"
    assert prefs["preferred_job_types"] == ["internship"]
    assert prefs["locations"] == ["Madrid"]


def test_user_mode_from_profile_filters_jobs_but_explicit_mode_wins(db):
    intern = make_offer("1", "Robotics Intern", job_type=JobType.INTERNSHIP)
    job = make_offer("2", "Robotics Engineer", job_type=JobType.FULL_TIME)
    db.save_offers([intern, job])
    db.save_profile(1, dict(ROBOTICS_PROFILE, seeking=["internship"]))

    _, batches = asyncio.run(
        prepare_batches(db, [FakeSource([])], PREFERENCES, KEYWORDS,
                        [1], 30, 10)
    )
    assert [o.source_id for o in batches[1]] == ["1"]

    db.set_search_mode(1, "both")
    _, batches = asyncio.run(
        prepare_batches(db, [FakeSource([])], PREFERENCES, KEYWORDS,
                        [1], 30, 10)
    )
    assert {o.source_id for o in batches[1]} == {"1", "2"}

# --- Motor de búsqueda: paralelismo, cortacircuitos y duplicados ---

def test_source_error_stops_the_remaining_queries_of_that_source(db):
    class CountingSource(FakeSource):
        calls = 0

        async def search(self, keywords, location="", limit=20):
            CountingSource.calls += 1
            raise SourceError("caída")

    CountingSource.calls = 0
    offers = asyncio.run(
        collect_offers(db, [CountingSource()], ["a", "b", "c"], 10)
    )
    assert offers == []
    assert CountingSource.calls == 1


def test_other_errors_do_not_stop_the_remaining_queries(db):
    class FlakySource(FakeSource):
        calls = 0

        async def search(self, keywords, location="", limit=20):
            FlakySource.calls += 1
            raise ValueError("palabra clave rara")

    FlakySource.calls = 0
    asyncio.run(collect_offers(db, [FlakySource()], ["a", "b"], 10))
    assert FlakySource.calls == 2


def test_failing_source_rests_after_repeated_failures(db):
    from engibot.search import BREAKER_FAILURES, source_is_resting

    label = "fake:Fake Co"
    assert source_is_resting(db, label) is False

    for _ in range(BREAKER_FAILURES):
        run_id = db.start_run(label, "q")
        db.finish_run(run_id, 0, 0, "SourceError")

    assert source_is_resting(db, label) is True

    class CountingSource(FakeSource):
        calls = 0

        async def search(self, keywords, location="", limit=20):
            CountingSource.calls += 1
            return []

    asyncio.run(collect_offers(db, [CountingSource()], ["q"], 10))
    assert CountingSource.calls == 0


def test_a_success_in_the_last_runs_keeps_the_source_active(db):
    from engibot.search import source_is_resting

    label = "fake:Fake Co"

    for error in ("SourceError", None, "SourceError"):
        run_id = db.start_run(label, "q")
        db.finish_run(run_id, 0, 0, error)

    assert source_is_resting(db, label) is False


def test_same_offer_from_two_sources_is_kept_once(db):
    a = make_offer("1", "Firmware Intern", location="Madrid")
    b = JobOffer(
        source="other", source_id="99", title="  FIRMWARE intern ",
        company="Acme", url="https://other.test/99", location="madrid",
    )

    offers = asyncio.run(collect_offers(
        db, [FakeSource([a]), FakeSource([b])], ["q"], 10
    ))
    assert len(offers) == 1


def test_identical_postings_inside_one_source_are_kept(db):
    first = make_offer("1", "Firmware Intern")
    second = make_offer("2", "Firmware Intern")
    offers = asyncio.run(
        collect_offers(db, [FakeSource([first, second])], ["q"], 10)
    )
    assert len(offers) == 2


def test_sources_run_concurrently_but_limited(db):
    import time

    state = {"active": 0, "peak": 0}

    class SlowSource(FakeSource):
        async def search(self, keywords, location="", limit=20):
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
            await asyncio.sleep(0.05)
            state["active"] -= 1
            return []

    sources = [SlowSource() for _ in range(8)]
    start = time.monotonic()
    asyncio.run(collect_offers(db, sources, ["q"], 10))
    elapsed = time.monotonic() - start
    assert 1 < state["peak"] <= 3
    assert elapsed < 8 * 0.05

def test_feedback_changes_the_order_of_pending_offers(db):
    from engibot.search import pending_for_user

    liked = [make_offer(str(i), "Python Engineer") for i in range(3)]
    new_python = make_offer("90", "Python Developer")
    new_other = JobOffer(
        source="fake", source_id="91", title="Firmware Developer",
        company="Other Co", url="https://example.com/91",
    )
    db.save_offers(liked + [new_python, new_other])
    keywords = dict(KEYWORDS, preferred_technologies=["Python", "C"])

    before = {
        o.source_id: o.score for o in
        pending_for_user(db, 1, "both", 0, PREFERENCES, keywords)
        if o.source_id in ("90", "91")
    }

    for offer in liked:
        db.set_feedback(1, offer.unique_id, "saved")

    after = {
        o.source_id: o.score for o in
        pending_for_user(db, 1, "both", 0, PREFERENCES, keywords)
    }
    assert after["90"] > before["90"]
    assert after["91"] == before["91"]