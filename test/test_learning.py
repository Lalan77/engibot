import sqlite3

import pytest

from engibot.database import Database
from engibot.learning import (
    ADJUSTMENT_TOTAL_CAP,
    MIN_EVIDENCE,
    Model,
    apply_learning,
    build_model,
    describe_model,
    feature_adjustment,
    learn_user_model,
    offer_features,
)
from engibot.models import JobOffer, JobType
from engibot.profile import load_catalog
from engibot.scoring import ScoreResult

CATALOG = load_catalog()


def make_offer(source_id="1", title="Firmware Engineer", company="Acme", **kw):
    return JobOffer(
        source="fake", source_id=source_id, title=title, company=company,
        url=f"https://example.com/{source_id}", **kw,
    )


def test_offer_features_come_from_title_company_and_type():
    offer = make_offer(
        title="FPGA Intern working with Python", company="Acme Corp",
        job_type=JobType.INTERNSHIP,
    )
    features = offer_features(offer, CATALOG)
    assert "area:FPGA" in features
    assert "tech:Python" in features
    assert "company:acme corp" in features
    assert "type:internship" in features


def test_description_is_not_used_for_features():
    offer = make_offer(title="Engineer", description="FPGA Python everywhere")
    features = offer_features(offer, CATALOG)
    assert not any(f.startswith(("area:", "tech:")) for f in features)


def test_saved_and_applied_count_in_favor_with_different_weight():
    model = build_model([
        (make_offer("1", "FPGA Engineer"), "saved", None),
        (make_offer("2", "FPGA Designer"), "applied", None),
    ], CATALOG)
    assert model.evidence["area:FPGA"] == [3.0, 0.0]


def test_discard_reason_decides_which_features_are_penalized():
    offer = make_offer("1", "FPGA Engineer", company="Canonical",
                       job_type=JobType.INTERNSHIP)

    def evidence(reason):
        return build_model([(offer, "discarded", reason)], CATALOG).evidence

    assert evidence("location") == {}
    assert set(evidence("company")) == {"company:canonical"}
    assert set(evidence("topic")) == {"area:FPGA"}
    assert set(evidence("level")) == {"type:internship"}
    unspecified = evidence(None)
    assert "company:canonical" in unspecified
    assert unspecified["area:FPGA"] == [0.0, 0.5]


def test_little_evidence_gives_no_adjustment():
    assert feature_adjustment(1.0, 0.0) == 0.0
    assert feature_adjustment(0.5, 0.5) == 0.0
    assert feature_adjustment(MIN_EVIDENCE, 0.0) > 0


def test_adjustment_grows_with_evidence_but_stays_bounded():
    few = feature_adjustment(2, 0)
    many = feature_adjustment(50, 0)
    assert 0 < few < many < 6.0
    assert feature_adjustment(0, 50) < 0


def test_apply_learning_raises_and_explains():
    model = Model({"area:FPGA": [3.0, 0.0]})
    result = ScoreResult(score=50.0)
    apply_learning(result, make_offer(title="FPGA Engineer"), model, CATALOG)
    assert result.score > 50.0
    assert "Aprendido de tu feedback" in result.explanation()
    assert "área FPGA" in result.explanation()


def test_apply_learning_penalizes_disliked_features():
    model = Model({"company:acme": [0.0, 4.0]})
    result = ScoreResult(score=50.0)
    apply_learning(result, make_offer(), model, CATALOG)
    assert result.score < 50.0


def test_total_adjustment_is_capped():
    model = Model({
        "area:FPGA": [30.0, 0.0], "tech:Python": [30.0, 0.0],
        "company:acme": [30.0, 0.0], "type:internship": [30.0, 0.0],
    })
    offer = make_offer(title="FPGA Python Intern", job_type=JobType.INTERNSHIP)
    result = ScoreResult(score=50.0)
    apply_learning(result, offer, model, CATALOG)
    assert result.score == 50.0 + ADJUSTMENT_TOTAL_CAP


def test_excluded_offers_and_empty_model_are_untouched():
    model = Model({"area:FPGA": [5.0, 0.0]})
    excluded = ScoreResult(score=0.0, excluded=True)
    apply_learning(excluded, make_offer(title="FPGA"), model, CATALOG)
    assert excluded.score == 0.0

    plain = ScoreResult(score=50.0)
    apply_learning(plain, make_offer(title="FPGA"), Model(), CATALOG)
    assert plain.score == 50.0


def test_learning_cannot_lift_an_offer_past_the_relevance_gate():
    model = Model({"company:acme": [20.0, 0.0]})
    result = ScoreResult(score=38.0, gated=True)
    apply_learning(result, make_offer(), model, CATALOG)
    assert result.score == 40.0


def test_score_stays_between_0_and_100():
    low = ScoreResult(score=3.0)
    apply_learning(low, make_offer(), Model({"company:acme": [0, 20.0]}), CATALOG)
    assert low.score == 0.0
    high = ScoreResult(score=97.0)
    apply_learning(high, make_offer(), Model({"company:acme": [20.0, 0]}), CATALOG)
    assert high.score == 100.0


def test_describe_model_lists_likes_and_dislikes():
    assert "Todavía no he aprendido nada" in describe_model(Model())
    text = describe_model(Model({
        "area:FPGA": [4.0, 0.0], "company:canonical": [0.0, 5.0],
    }))
    assert "Te gusta:" in text and "área FPGA" in text
    assert "empresa canonical" in text


# --- Base de datos: motivo del feedback ---

@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


def test_feedback_reason_is_stored_and_listed(db):
    offer = make_offer("1", "FPGA Engineer")
    db.save_offers([offer])
    db.set_feedback(1, offer.unique_id, "discarded")
    db.set_feedback_reason(1, offer.unique_id, "topic")
    [(stored, state, reason)] = db.list_feedback(1)
    assert stored.title == "FPGA Engineer"
    assert (state, reason) == ("discarded", "topic")
    assert db.list_feedback(2) == []


def test_changing_the_state_resets_the_reason(db):
    offer = make_offer("1")
    db.save_offers([offer])
    db.set_feedback(1, offer.unique_id, "discarded", "company")
    db.set_feedback(1, offer.unique_id, "saved")
    assert db.list_feedback(1)[0][1:] == ("saved", None)


def test_old_databases_get_the_reason_column(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE feedback (user_id INTEGER NOT NULL, offer_id TEXT NOT NULL,"
        " state TEXT NOT NULL, updated_at TEXT NOT NULL,"
        " PRIMARY KEY (user_id, offer_id));"
        "INSERT INTO feedback VALUES (1, 'x', 'saved', '2026-01-01');"
    )
    conn.commit()
    conn.close()
    database = Database(path)
    columns = {r["name"] for r in database._conn.execute(
        "PRAGMA table_info(feedback)")}
    assert "reason" in columns
    database.close()


def test_learn_user_model_reads_the_database(db):
    offers = [make_offer(str(i), "FPGA Engineer") for i in range(3)]
    db.save_offers(offers)
    for offer in offers:
        db.set_feedback(1, offer.unique_id, "saved")
    model = learn_user_model(db, 1, CATALOG)
    assert model.evidence["area:FPGA"] == [3.0, 0.0]
    assert not learn_user_model(db, 2, CATALOG)