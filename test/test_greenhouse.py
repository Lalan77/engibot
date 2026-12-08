
import asyncio

import httpx
import pytest

from engibot.models import JobType, WorkMode

from engibot.sources.base import SourceError

from engibot.sources.greenhouse import (
    GreenhouseSource,
    clean_html,
)


# ==================================================
# DATOS DE PRUEBA
# ==================================================

def create_test_source():

    return GreenhouseSource(
        company="Empresa de prueba",
        board_token="test_company"
    )


def create_test_job(**kwargs):

    job = {
        "id": 12345,
        "title": "Junior FPGA Engineer",
        "location": {
            "name": "Madrid - Hybrid"
        },
        "content": (
            "<p>Desarrollo de sistemas embebidos "
            "mediante FPGA y VHDL.</p>"
        ),
        "absolute_url": (
            "https://example.com/job/12345"
        ),
    }

    job.update(kwargs)

    return job


# ==================================================
# PRUEBAS DE NORMALIZACIÓN
# ==================================================

def test_source_name():

    source = create_test_source()

    assert source.name == "greenhouse"


def test_clean_html():

    text = clean_html(
        "<p>Ingeniero <b>FPGA</b></p>"
    )

    assert text == "Ingeniero FPGA"


def test_encoded_html():

    text = clean_html(
        "&lt;p&gt;Ingeniero FPGA&lt;/p&gt;"
    )

    assert text == "Ingeniero FPGA"


def test_normalize_offer():

    source = create_test_source()

    offer = source.normalize_offer(
        create_test_job()
    )

    assert offer.title == "Junior FPGA Engineer"
    assert offer.company == "Empresa de prueba"
    assert offer.location == "Madrid - Hybrid"
    assert offer.source == "greenhouse"
    assert offer.source_id == "test_company:12345"

    assert offer.job_type == JobType.JUNIOR
    assert offer.work_mode == WorkMode.HYBRID


def test_missing_job_id():

    source = create_test_source()

    job = create_test_job()

    del job["id"]

    with pytest.raises(ValueError):

        source.normalize_offer(job)


# ==================================================
# PRUEBAS DE CLASIFICACIÓN
# ==================================================

def test_internship_detection():

    source = create_test_source()

    result = source.detect_job_type(
        "Embedded Software Intern"
    )

    assert result == JobType.INTERNSHIP


def test_junior_detection():

    source = create_test_source()

    result = source.detect_job_type(
        "Graduate Software Engineer"
    )

    assert result == JobType.JUNIOR


def test_unknown_job_type():

    source = create_test_source()

    result = source.detect_job_type(
        "Software Engineer"
    )

    assert result == JobType.UNKNOWN


def test_remote_detection():

    source = create_test_source()

    result = source.detect_work_mode(
        "Remote - Spain"
    )

    assert result == WorkMode.REMOTE


def test_hybrid_detection():

    source = create_test_source()

    result = source.detect_work_mode(
        "Madrid - Hybrid"
    )

    assert result == WorkMode.HYBRID


def test_on_site_detection():

    source = create_test_source()

    result = source.detect_work_mode(
        "Madrid - Presencial"
    )

    assert result == WorkMode.ON_SITE


def test_unknown_work_mode():

    source = create_test_source()

    result = source.detect_work_mode(
        "Madrid"
    )

    assert result == WorkMode.UNKNOWN


# ==================================================
# PRUEBAS DE BÚSQUEDA
# ==================================================

def test_invalid_keywords():

    source = create_test_source()

    with pytest.raises(ValueError):

        asyncio.run(
            source.search(
                keywords="",
                limit=5
            )
        )


def test_invalid_limit():

    source = create_test_source()

    with pytest.raises(ValueError):

        asyncio.run(
            source.search(
                keywords="FPGA",
                limit=0
            )
        )


def test_search_results(monkeypatch):

    source = create_test_source()

    jobs = [
        create_test_job(),

        create_test_job(
            id=12346,
            location={"name": "Berlin"}
        ),

        create_test_job(
            id=12347,
            title="Accountant",
            content="Contabilidad y finanzas."
        ),

        create_test_job(
            id=12348,
            title="FPGA Developer"
        ),
    ]

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json={"jobs": jobs},
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    offers = asyncio.run(
        source.search(
            keywords="FPGA",
            location="Madrid",
            limit=1
        )
    )

    assert len(offers) == 1
    assert offers[0].title == "Junior FPGA Engineer"


def test_http_error(monkeypatch):

    source = create_test_source()

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=404,
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    with pytest.raises(SourceError, match="404"):

        asyncio.run(
            source.search(
                keywords="FPGA",
                limit=5
            )
        )
