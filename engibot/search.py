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


def rescore_all(
    db: Database, preferences: dict, keywords: dict
) -> int:
    """Recalcula la puntuación de todas las ofertas guardadas.

    Así los cambios de preferencias, palabras clave o scoring se
    aplican también a las ofertas ya almacenadas. Devuelve cuántas
    puntuaciones han cambiado.
    """

    changed = 0

    for offer in db.list_offers(limit=10**9):

        score = score_offer(offer, preferences, keywords).score

        if offer.score != score:
            db.update_score(offer.unique_id, score)
            changed += 1

    return changed

def pending_for_user(
    db: Database,
    user_id: int,
    mode: str,
    min_score: float,
) -> list[JobOffer]:
    """Ofertas guardadas que el usuario aún no ha visto.

    Excluye las ya enviadas, las que ya tienen feedback del usuario
    y las que no encajan con su modo. Mejor puntuación primero.
    """

    return select_for_user(
        db.list_unseen(user_id, min_score), mode, min_score, 10**9
    )


async def prepare_batches(
    db: Database,
    sources: list[JobSource],
    preferences: dict,
    keywords: dict,
    user_ids,
    min_score: float,
    batch_size: int,
) -> tuple[int | None, dict[int, list[JobOffer]]]:
    """Decide qué enviar a cada usuario.

    Solo busca ofertas nuevas si a algún usuario le quedan menos de
    batch_size pendientes. Devuelve (nuevas o None si no se buscó,
    lote por usuario).
    """

    rescore_all(db, preferences, keywords)

    default_mode = preferences.get("search_mode", "both")

    def pending(user_id: int) -> list[JobOffer]:
        mode = db.get_search_mode(user_id, default_mode)
        return pending_for_user(db, user_id, mode, min_score)

    searched = None

    if any(len(pending(user)) < batch_size for user in user_ids):
        searched = len(
            await run_cycle(db, sources, preferences, keywords)
        )

    return searched, {
        user: pending(user)[:batch_size] for user in user_ids
    }