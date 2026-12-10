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