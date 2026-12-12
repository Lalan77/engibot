import pytest

from engibot.database import Database
from engibot.models import JobOffer


def make_offer(source_id="1", score=None, **kwargs) -> JobOffer:
    return JobOffer(
        source="lever",
        source_id=source_id,
        title="Embedded Engineer",
        company="Acme",
        url=f"https://example.com/jobs/{source_id}",
        score=score,
        technologies=["C", "FreeRTOS"],
        **kwargs,
    )


@pytest.fixture
def db():
    with Database(":memory:") as database:
        yield database


def test_save_new_offer_returns_true(db):
    assert db.save_offer(make_offer()) is True
    assert db.count_offers() == 1


def test_duplicate_offer_is_ignored(db):
    db.save_offer(make_offer())
    assert db.save_offer(make_offer()) is False
    assert db.count_offers() == 1


def test_save_offers_returns_only_new(db):
    db.save_offer(make_offer("1"))
    new = db.save_offers([make_offer("1"), make_offer("2")])
    assert [o.source_id for o in new] == ["2"]


def test_roundtrip_preserves_data(db):
    original = make_offer(location="Madrid")
    db.save_offer(original)
    loaded = db.get_offer(original.unique_id)
    assert loaded.title == original.title
    assert loaded.location == "Madrid"
    assert loaded.technologies == ["C", "FreeRTOS"]
    assert loaded.discovered_at == original.discovered_at


def test_get_missing_offer_returns_none(db):
    assert db.get_offer("nope") is None


def test_update_score_and_ordering(db):
    a, b = make_offer("1"), make_offer("2")
    db.save_offers([a, b])
    db.update_score(a.unique_id, 40)
    db.update_score(b.unique_id, 90)
    ids = [o.source_id for o in db.list_offers()]
    assert ids == ["2", "1"]


def test_update_score_invalid(db):
    offer = make_offer()
    db.save_offer(offer)
    with pytest.raises(ValueError):
        db.update_score(offer.unique_id, 101)


def test_min_score_and_unnotified_filters(db):
    a, b = make_offer("1", score=80), make_offer("2", score=50)
    db.save_offers([a, b])
    assert [o.source_id for o in db.list_offers(min_score=70)] == ["1"]
    db.mark_notified(a.unique_id)
    assert db.list_offers(min_score=70, only_unnotified=True) == []


def test_feedback_set_update_and_invalid(db):
    offer = make_offer()
    db.save_offer(offer)
    db.set_feedback(1, offer.unique_id, "saved")
    assert db.get_feedback(1, offer.unique_id) == "saved"
    db.set_feedback(1, offer.unique_id, "applied")
    assert db.get_feedback(1, offer.unique_id) == "applied"
    with pytest.raises(ValueError):
        db.set_feedback(1, offer.unique_id, "otro")


def test_discarded_offers_hidden_per_user(db):
    offer = make_offer(score=90)
    db.save_offer(offer)
    db.set_feedback(1, offer.unique_id, "discarded")
    assert db.list_offers(user_id=1) == []
    assert len(db.list_offers(user_id=2)) == 1


def test_list_by_state(db):
    offer = make_offer()
    db.save_offer(offer)
    db.set_feedback(1, offer.unique_id, "saved")
    assert len(db.list_by_state(1, "saved")) == 1
    assert db.list_by_state(1, "applied") == []


def test_runs_and_stats(db):
    db.save_offer(make_offer())
    run = db.start_run("lever", "embedded")
    db.finish_run(run, found=5, new=1)
    run2 = db.start_run("greenhouse", "fpga")
    db.finish_run(run2, found=0, new=0, error="timeout")
    stats = db.stats()
    assert stats["offers"] == 1
    assert stats["offers_by_source"] == {"lever": 1}
    assert stats["runs"] == 2
    assert stats["found"] == 5
    assert stats["new"] == 1
    assert stats["errors"] == 1

def test_search_mode_default_set_and_invalid(db):
    assert db.get_search_mode(1) == "both"
    db.set_search_mode(1, "internships")
    assert db.get_search_mode(1) == "internships"
    assert db.get_search_mode(2) == "both"
    with pytest.raises(ValueError):
        db.set_search_mode(1, "otro")

def test_find_offer_id_by_prefix(db):
    offer = make_offer("1")
    db.save_offer(offer)
    assert db.find_offer_id(offer.unique_id[:32]) == offer.unique_id
    assert db.find_offer_id("zzzz") is None


def test_reset_user_only_affects_that_user(db):
    offer = make_offer("1", score=80)
    db.save_offer(offer)
    for user in (1, 2):
        db.set_feedback(user, offer.unique_id, "saved")
        db.mark_sent(user, offer.unique_id)
    db.set_search_mode(1, "internships")

    deleted = db.reset_user(1)

    assert deleted["feedback"] == 1
    assert db.get_feedback(1, offer.unique_id) is None
    assert db.get_feedback(2, offer.unique_id) == "saved"
    assert db.get_search_mode(1) == "both"
    assert db.count_offers() == 1
    assert len(db.list_unseen(1, 0)) == 1
    assert db.list_unseen(2, 0) == []


def test_reset_all_empties_everything(db):
    offer = make_offer("1", score=80)
    db.save_offer(offer)
    db.set_feedback(1, offer.unique_id, "saved")
    db.mark_sent(1, offer.unique_id)
    db.set_search_mode(1, "jobs")
    db.finish_run(db.start_run("lever", "x"), 1, 1)

    db.reset_all()

    stats = db.stats()
    assert stats["offers"] == 0
    assert stats["runs"] == 0
    assert db.get_feedback(1, offer.unique_id) is None
    assert db.get_search_mode(1) == "both"

def test_profile_save_get_and_replace(db):
    assert db.get_profile(1) is None
    db.save_profile(1, {"areas": ["IoT"], "texto": "ñ"})
    assert db.get_profile(1) == {"areas": ["IoT"], "texto": "ñ"}
    db.save_profile(1, {"areas": ["FPGA"]})
    assert db.get_profile(1) == {"areas": ["FPGA"]}
    assert db.get_profile(2) is None


def test_reset_user_deletes_profile(db):
    db.save_profile(1, {"areas": ["IoT"]})
    db.save_profile(2, {"areas": ["FPGA"]})
    db.reset_user(1)
    assert db.get_profile(1) is None
    assert db.get_profile(2) is not None