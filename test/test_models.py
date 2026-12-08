
import pytest

from engibot.models import JobOffer, JobType, WorkMode


# ==================================================
# OFERTA DE PRUEBA
# ==================================================

def create_test_offer(**kwargs):

    data = {
        "source": "test",
        "source_id": "12345",
        "title": "Ingeniero FPGA",
        "company": "Empresa de prueba",
        "url": "https://example.com/oferta",
        "location": "Madrid",
        "job_type": JobType.INTERNSHIP,
        "work_mode": WorkMode.HYBRID,
    }

    data.update(kwargs)

    return JobOffer(**data)


# ==================================================
# PRUEBAS
# ==================================================

def test_create_offer():

    offer = create_test_offer()

    assert offer.title == "Ingeniero FPGA"
    assert offer.location == "Madrid"
    assert offer.job_type == JobType.INTERNSHIP
    assert offer.work_mode == WorkMode.HYBRID


def test_normalization():

    offer = create_test_offer(
        source="  TEST  ",
        title="  Ingeniero FPGA  "
    )

    assert offer.source == "test"
    assert offer.title == "Ingeniero FPGA"


def test_unique_id():

    offer1 = create_test_offer()
    offer2 = create_test_offer()

    assert offer1.unique_id == offer2.unique_id
    assert len(offer1.unique_id) == 64


def test_different_sources():

    offer1 = create_test_offer(source="source1")
    offer2 = create_test_offer(source="source2")

    assert offer1.unique_id != offer2.unique_id


def test_invalid_title():

    with pytest.raises(ValueError):

        create_test_offer(title="")


def test_invalid_url():

    with pytest.raises(ValueError):

        create_test_offer(url="invalid-url")


def test_invalid_score():

    with pytest.raises(ValueError):

        create_test_offer(score=150)


def test_invalid_salary():

    with pytest.raises(ValueError):

        create_test_offer(
            salary_min=30000,
            salary_max=20000
        )


def test_independent_technologies():

    offer1 = create_test_offer()
    offer2 = create_test_offer()

    offer1.technologies.append("FPGA")

    assert offer1.technologies == ["FPGA"]
    assert offer2.technologies == []


def test_unknown_score():

    offer = create_test_offer()

    assert offer.score is None


def test_summary():

    offer = create_test_offer()

    assert "Ingeniero FPGA" in offer.summary()
    assert "Madrid" in offer.summary()
    assert "Pendiente" in offer.summary()
