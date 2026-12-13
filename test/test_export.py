import pytest

from engibot.database import Database
from engibot.export import COLUMNS, rows_to_csv, safe_cell
from engibot.models import JobOffer


def make_offer(source_id, title="Firmware Engineer", **kw):
    return JobOffer(
        source="fake", source_id=source_id, title=title, company="Acme",
        url=f"https://example.com/{source_id}", **kw,
    )


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


def test_safe_cell_blocks_formula_injection():
    assert safe_cell("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert safe_cell("+34 600") == "'+34 600"
    assert safe_cell("-1") == "'-1"
    assert safe_cell("@cmd") == "'@cmd"
    assert safe_cell("Firmware Engineer") == "Firmware Engineer"
    assert safe_cell(None) == ""
    assert safe_cell(65.5) == "65.5"


def test_csv_has_bom_header_and_escaped_rows():
    data = rows_to_csv([
        {"title": "=EVIL()", "company": "A;B", "score": 70.0,
         "state": "saved"},
    ])
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0].split(";")[0] == "Puesto"
    assert len(lines[0].split(";")) == len(COLUMNS)
    assert lines[1].startswith("'=EVIL();")
    assert '"A;B"' in lines[1]


def test_export_rows_join_feedback_and_notifications(db):
    offer = make_offer("1")
    other = make_offer("2", "Sales Rep")
    db.save_offers([offer, other])
    db.mark_sent(1, offer.unique_id)
    db.set_feedback(1, offer.unique_id, "saved")
    db.set_feedback(1, other.unique_id, "discarded", "topic")
    db.set_feedback(2, other.unique_id, "applied")

    rows = db.export_rows(1)
    assert {r["title"] for r in rows} == {"Firmware Engineer", "Sales Rep"}
    by_title = {r["title"]: r for r in rows}
    assert by_title["Firmware Engineer"]["sent_at"] is not None
    assert by_title["Sales Rep"]["sent_at"] is None
    assert by_title["Sales Rep"]["reason"] == "topic"
    assert db.export_rows(3) == []


def test_user_stats_counts_states_reasons_and_scores(db):
    a = make_offer("1", score=80.0)
    b = make_offer("2", "Other", score=40.0)
    c = make_offer("3", "Third", score=50.0)
    db.save_offers([a, b, c])
    db.mark_sent(1, a.unique_id)
    db.mark_sent(1, b.unique_id)
    db.set_feedback(1, a.unique_id, "saved")
    db.set_feedback(1, b.unique_id, "discarded", "company")
    db.set_feedback(1, c.unique_id, "discarded")

    stats = db.user_stats(1)
    assert stats["notified"] == 2
    assert stats["states"] == {"saved": 1, "discarded": 2}
    assert stats["reasons"] == {"company": 1, "none": 1}
    assert stats["average_score"]["saved"] == 80.0
    assert stats["average_score"]["discarded"] == 45.0
    assert db.user_stats(9)["states"] == {}