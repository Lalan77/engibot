import logging

from engibot.config import RESOURCE_DIR
from engibot.database import Database
from engibot.models import JobOffer
from engibot.preferences import PreferencesError, load_json
from engibot.scoring import matches_mode, score_offer
from engibot.sources.base import JobSource
from engibot.sources.greenhouse import GreenhouseSource
from engibot.sources.lever import LeverSource


logger = logging.getLogger(__name__)

COMPANIES_FILE = RESOURCE_DIR / "companies.json"


# ==================================================
# FUENTES
# ==================================================

def load_companies() -> dict:
    """Carga la lista de empresas por fuente."""

    return load_json(COMPANIES_FILE)


def build_sources(companies: dict) -> list[JobSource]:
    """Crea un conector por cada empresa habilitada."""

    sources: list[JobSource] = []

    for item in companies.get("greenhouse", []):

        if item.get("enabled", True):
            sources.append(
                GreenhouseSource(item["name"], item["board_token"])
            )

    for item in companies.get("lever", []):

        if item.get("enabled", True):
            sources.append(
                LeverSource(
                    item["name"],
                    item["site"],
                    item.get("region", "global"),
                )
            )

    if not sources:
        raise PreferencesError(
            "No hay ninguna empresa habilitada en companies.json."
        )

    return sources


# ==================================================
# CICLO DE BÚSQUEDA
# ==================================================

async def collect_offers(
    db: Database,
    sources: list[JobSource],
    queries: list[str],
    limit: int,
) -> list[JobOffer]:
    """Consulta todas las fuentes y elimina duplicados."""

    collected: dict[str, JobOffer] = {}

    for source in sources:

        label = f"{source.name}:{getattr(source, 'company', '')}"

        for query in queries:

            run_id = db.start_run(label, query)

            try:
                offers = await source.search(query, "", limit)

            except Exception as error:

                logger.warning(
                    "Fallo en %s (%s): %s",
                    label, query, type(error).__name__,
                )
                db.finish_run(run_id, 0, 0, type(error).__name__)
                continue

            new_here = 0

            for offer in offers:

                if offer.unique_id not in collected:
                    collected[offer.unique_id] = offer
                    new_here += 1

            db.finish_run(run_id, len(offers), new_here)

    return list(collected.values())


async def run_cycle(
    db: Database,
    sources: list[JobSource],
    preferences: dict,
    keywords: dict,
) -> list[JobOffer]:
    """Percibe, puntúa y almacena. Devuelve las ofertas nuevas."""

    offers = await collect_offers(
        db,
        sources,
        keywords["search_queries"],
        preferences["max_results_per_source"],
    )

    for offer in offers:
        offer.score = score_offer(offer, preferences, keywords).score

    return db.save_offers(offers)


def select_for_user(
    offers: list[JobOffer],
    mode: str,
    min_score: float,
    max_items: int,
) -> list[JobOffer]:
    """Elige las ofertas a notificar a un usuario."""

    candidates = [
        offer for offer in offers
        if offer.score is not None
        and offer.score >= min_score
        and matches_mode(offer, mode)
    ]

    candidates.sort(key=lambda offer: offer.score, reverse=True)

    return candidates[:max_items]