
import asyncio

import httpx
import pytest

from engibot.models import JobType, WorkMode
from engibot.sources.base import SourceError
from engibot.sources.lever import LeverSource


# ==================================================
# DATOS DE PRUEBA
# ==================================================

def create_test_source(**kwargs):

    data = {
        "company": "Empresa de prueba",
        "site": "test_company",
        "region": "global",
    }

    data.update(kwargs)

    return LeverSource(**data)


def create_test_job(**kwargs):

    job = {
        "id": "test-12345",

        "text": "Junior Embedded Software Engineer",

        "categories": {
            "commitment": "Full Time",
            "department": "Engineering",
            "location": "Madrid, Spain",
            "team": "Embedded Systems",
            "allLocations": [
                "Madrid, Spain",
                "Barcelona, Spain"
            ],
        },

        "descriptionPlain": (
            "Desarrollo de sistemas embebidos."
        ),

        "lists": [
            {
                "text": "Requisitos",
                "content": (
                    "<ul>"
                    "<li>Programación en C y C++</li>"
                    "<li>Conocimientos de ESP32</li>"
                    "<li>Experiencia con FreeRTOS</li>"
                    "</ul>"
                )
            }
        ],

        "additionalPlain": (
            "Posibilidad de formación continua."
        ),

        "workplaceType": "hybrid",

        "hostedUrl": (
            "https://example.com/job/test-12345"
        ),
    }

    job.update(kwargs)

    return job


# ==================================================
# PRUEBAS DE CONFIGURACIÓN
# ==================================================

def test_source_name():

    source = create_test_source()

    assert source.name == "lever"


def test_global_api_url():

    source = create_test_source()

    assert source.api_url == (
        "https://api.lever.co/v0/postings/test_company"
    )


def test_european_api_url():

    source = create_test_source(region="eu")

    assert source.api_url == (
        "https://api.eu.lever.co/v0/postings/test_company"
    )


def test_invalid_region():

    with pytest.raises(ValueError):

        create_test_source(region="invalid")


def test_invalid_site():

    with pytest.raises(ValueError):

        create_test_source(site="invalid/site")


# ==================================================
# PRUEBAS DE NORMALIZACIÓN
# ==================================================

def test_normalize_offer():

    source = create_test_source()

    offer = source.normalize_offer(
        create_test_job()
    )

    assert offer.source == "lever"

    assert offer.source_id == (
        "global:test_company:test-12345"
    )

    assert offer.title == (
        "Junior Embedded Software Engineer"
    )

    assert offer.company == "Empresa de prueba"

    assert offer.job_type == JobType.JUNIOR

    assert offer.work_mode == WorkMode.HYBRID

    assert offer.url == (
        "https://example.com/job/test-12345"
    )


def test_multiple_locations():

    source = create_test_source()

    offer = source.normalize_offer(
        create_test_job()
    )

    assert offer.location == (
        "Madrid, Spain | Barcelona, Spain"
    )


def test_missing_job_id():

    source = create_test_source()

    job = create_test_job()

    del job["id"]

    with pytest.raises(ValueError):

        source.normalize_offer(job)


def test_extract_description():

    source = create_test_source()

    description = source.extract_description(
        create_test_job()
    )

    assert "Desarrollo de sistemas embebidos" in description

    assert "Requisitos" in description

    assert "C y C++" in description

    assert "ESP32" in description

    assert "FreeRTOS" in description

    assert "formación continua" in description

    assert "<li>" not in description


def test_html_description():

    source = create_test_source()

    job = create_test_job(
        descriptionPlain=None,
        description="<p>Ingeniero <b>FPGA</b></p>",
        lists=[],
        additionalPlain=None,
    )

    description = source.extract_description(job)

    assert description == "Ingeniero FPGA"


def test_missing_optional_fields():

    source = create_test_source()

    job = {
        "id": "minimal-123",
        "text": "Software Engineer",
        "hostedUrl": "https://example.com/job/123",
    }

    offer = source.normalize_offer(job)

    assert offer.location == ""
    assert offer.description == ""
    assert offer.job_type == JobType.UNKNOWN
    assert offer.work_mode == WorkMode.UNKNOWN
    assert offer.salary_min is None
    assert offer.published_at is None


# ==================================================
# PRUEBAS DE CLASIFICACIÓN DEL EMPLEO
# ==================================================

@pytest.mark.parametrize(
    "title, commitment, expected",
    [
        (
            "FPGA Intern",
            "Full Time",
            JobType.INTERNSHIP
        ),
        (
            "Junior Firmware Engineer",
            "Full Time",
            JobType.JUNIOR
        ),
        (
            "Graduate Engineer",
            "",
            JobType.JUNIOR
        ),
        (
            "Hardware Engineer",
            "Full Time",
            JobType.FULL_TIME
        ),
        (
            "Software Engineer",
            "Part Time",
            JobType.PART_TIME
        ),
        (
            "Embedded Developer",
            "Freelance",
            JobType.FREELANCE
        ),
        (
            "Electronics Engineer",
            "Temporary",
            JobType.TEMPORARY
        ),
        (
            "Engineer",
            "",
            JobType.UNKNOWN
        ),
    ]
)
def test_job_type_detection(
    title,
    commitment,
    expected
):

    source = create_test_source()

    result = source.detect_job_type(
        title,
        commitment
    )

    assert result == expected


# ==================================================
# PRUEBAS DE MODALIDAD DE TRABAJO
# ==================================================

@pytest.mark.parametrize(
    "workplace_type, location, commitment, expected",
    [
        (
            "remote",
            "Spain",
            "",
            WorkMode.REMOTE
        ),
        (
            "hybrid",
            "Madrid",
            "",
            WorkMode.HYBRID
        ),
        (
            "onsite",
            "Madrid",
            "",
            WorkMode.ON_SITE
        ),
        (
            "",
            "Remote - Spain",
            "",
            WorkMode.REMOTE
        ),
        (
            "",
            "Madrid - Hybrid",
            "",
            WorkMode.HYBRID
        ),
        (
            "",
            "Madrid",
            "Remote",
            WorkMode.REMOTE
        ),
        (
            "",
            "Madrid",
            "",
            WorkMode.UNKNOWN
        ),
        (
            "hybrid",
            "Remote - Spain",
            "",
            WorkMode.HYBRID
        ),
    ]
)
def test_work_mode_detection(
    workplace_type,
    location,
    commitment,
    expected
):

    source = create_test_source()

    result = source.detect_work_mode(
        workplace_type,
        location,
        commitment
    )

    assert result == expected


# ==================================================
# VALIDACIÓN DE BÚSQUEDAS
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
                keywords="embedded",
                limit=0
            )
        )


# ==================================================
# PRUEBAS DE BÚSQUEDAS SIMULADAS
# ==================================================

def test_search_results(monkeypatch):

    source = create_test_source()

    jobs = [
        create_test_job(),

        create_test_job(
            id="test-2",
            text="Embedded Engineer",
            categories={
                "location": "Berlin, Germany",
                "allLocations": ["Berlin, Germany"],
            }
        ),

        create_test_job(
            id="test-3",
            text="Accountant",
            descriptionPlain="Contabilidad.",
            lists=[],
            additionalPlain="Finanzas."
        ),

        create_test_job(
            id="test-4",
            text="Embedded Developer"
        ),
    ]

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json=jobs,
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    offers = asyncio.run(
        source.search(
            keywords="embedded",
            location="Madrid",
            limit=10
        )
    )

    assert len(offers) == 2

    assert offers[0].title == (
        "Junior Embedded Software Engineer"
    )

    assert offers[1].title == (
        "Embedded Developer"
    )


def test_search_alternative_location(monkeypatch):

    source = create_test_source()

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json=[create_test_job()],
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    offers = asyncio.run(
        source.search(
            keywords="embedded",
            location="Barcelona",
            limit=5
        )
    )

    assert len(offers) == 1


def test_search_limit(monkeypatch):

    source = create_test_source()

    jobs = [
        create_test_job(id=f"test-{index}")
        for index in range(10)
    ]

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json=jobs,
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    offers = asyncio.run(
        source.search(
            keywords="embedded",
            limit=3
        )
    )

    assert len(offers) == 3


def test_no_results(monkeypatch):

    source = create_test_source()

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json=[],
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
            limit=5
        )
    )

    assert offers == []


# ==================================================
# PRUEBAS DE GESTIÓN DE ERRORES
# ==================================================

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


def test_connection_error(monkeypatch):

    source = create_test_source()

    async def fake_get(self, url, **kwargs):

        raise httpx.ConnectError(
            "Error de conexión simulado",
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    with pytest.raises(SourceError):

        asyncio.run(
            source.search(
                keywords="FPGA",
                limit=5
            )
        )


def test_unexpected_response(monkeypatch):

    source = create_test_source()

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json={"unexpected": "response"},
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    with pytest.raises(
        SourceError,
        match="Respuesta inesperada"
    ):

        asyncio.run(
            source.search(
                keywords="FPGA",
                limit=5
            )
        )


def test_invalid_offer_is_ignored(monkeypatch):

    source = create_test_source()

    jobs = [
        {
            "text": "Oferta inválida"
        },
        create_test_job(),
    ]

    async def fake_get(self, url, **kwargs):

        return httpx.Response(
            status_code=200,
            json=jobs,
            request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(
        httpx.AsyncClient,
        "get",
        fake_get
    )

    offers = asyncio.run(
        source.search(
            keywords="embedded",
            limit=5
        )
    )

    assert len(offers) == 1

    assert offers[0].title == (
        "Junior Embedded Software Engineer"
    )
