"""Sondeo de fuentes de ofertas en España (solo lectura, no guarda nada).

Uso:  python probe_sources.py
Opcional (Adzuna): ADZUNA_APP_ID y ADZUNA_APP_KEY como variables de entorno.
"""

import asyncio
import os

import httpx

HEADERS = {"User-Agent": "EngiBot/0.1.0 (educational project)"}
SPAIN = ["spain", "españa", "espana", "madrid", "barcelona", "valencia",
         "sevilla", "bilbao", "málaga", "malaga", "zaragoza"]
ENGINEERING = ["engineer", "ingenier", "embedded", "firmware", "fpga",
               "hardware", "developer", "software", "robot", "iot",
               "intern", "prácticas", "practicas", "becari", "junior"]

# Empresas con presencia en España cuyo tablón podría existir (SIN verificar:
# un 404 solo significa que ese nombre no existe en ese ATS).
CANDIDATES = [
    "feverup", "glovo", "cabify", "typeform", "wallapop", "factorial",
    "jobandtalent", "opencosmos", "sateliot", "satlantis", "arquimea",
    "zeleros", "tupl",
]


def has(text: str, terms: list[str]) -> bool:
    text = text.lower()
    return any(term in text for term in terms)


def show(label: str, jobs: list[tuple[str, str]]):
    spain = [(t, l) for t, l in jobs if has(l, SPAIN)]
    eng = [(t, l) for t, l in spain if has(t, ENGINEERING)]
    print(f"{label}: {len(jobs)} ofertas | en España: {len(spain)} "
          f"| de ingeniería/software: {len(eng)}")
    for title, location in eng[:3]:
        print(f"    - {title[:60]} ({location[:30]})")


async def get(client, url, **params):
    try:
        response = await client.get(url, params=params or None)
        return response
    except httpx.HTTPError as error:
        print(f"    (error de red: {type(error).__name__})")
        return None


async def probe_arbeitnow(client):
    jobs, url = [], "https://www.arbeitnow.com/api/job-board-api"

    for _ in range(4):
        response = await get(client, url)

        if response is None or response.status_code != 200:
            print(f"Arbeitnow: HTTP {getattr(response, 'status_code', '-')}")
            break

        data = response.json()
        jobs += [(j.get("title", ""), j.get("location", ""))
                 for j in data.get("data", [])]
        url = (data.get("links") or {}).get("next")

        if not url:
            break

    if jobs:
        show("Arbeitnow (4 páginas)", jobs)


async def probe_adzuna(client):
    app_id = os.getenv("ADZUNA_APP_ID")
    app_key = os.getenv("ADZUNA_APP_KEY")

    if not (app_id and app_key):
        print("Adzuna: omitido (faltan ADZUNA_APP_ID / ADZUNA_APP_KEY)")
        return

    for country in ("gb", "es"):
        response = await get(
            client,
            f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
            app_id=app_id, app_key=app_key, what="engineer",
            results_per_page=20,
        )

        if response is None:
            return

        if response.status_code != 200:
            print(f"Adzuna {country}: HTTP {response.status_code} "
                  f"{response.text[:80]!r}")
            continue

        results = response.json().get("results", [])
        sample = results[0] if results else {}
        print(f"Adzuna {country}: OK, {len(results)} resultados "
              f"(descripción de ejemplo: "
              f"{len(sample.get('description', ''))} caracteres)")


async def probe_boards(client):
    for name in CANDIDATES:
        found = []

        response = await get(
            client, f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs"
        )

        if response is not None and response.status_code == 200:
            jobs = [(j.get("title", ""), (j.get("location") or {}).get("name", ""))
                    for j in response.json().get("jobs", [])]
            found.append(("greenhouse", jobs))

        response = await get(
            client, f"https://api.lever.co/v0/postings/{name}",
            mode="json",
        )

        if response is not None and response.status_code == 200:
            jobs = [(j.get("text", ""),
                     (j.get("categories") or {}).get("location", "") or "")
                    for j in response.json()]
            found.append(("lever", jobs))

        if not found:
            print(f"{name}: no encontrado en Greenhouse ni Lever")

        for ats, jobs in found:
            show(f"{name} [{ats}]", jobs)

        await asyncio.sleep(0.5)


async def main():
    async with httpx.AsyncClient(timeout=20, headers=HEADERS,
                                 follow_redirects=True) as client:
        await probe_arbeitnow(client)
        await probe_adzuna(client)
        print("\nTablones de empresas candidatas:")
        await probe_boards(client)


if __name__ == "__main__":
    asyncio.run(main())