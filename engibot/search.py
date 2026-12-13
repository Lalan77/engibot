import logging
import asyncio
from datetime import datetime, timedelta, timezone

from engibot.config import RESOURCE_DIR
from engibot.database import Database
from engibot.models import JobOffer
from engibot.preferences import PreferencesError, load_json
from engibot.scoring import matches_mode, normalize, score_offer
from engibot.sources.base import JobSource, SourceError
from engibot.sources.greenhouse import GreenhouseSource
from engibot.sources.lever import LeverSource
from engibot.learning import apply_learning, learn_user_model
from engibot.profile import (
    ProfessionalProfile,
    load_catalog,
    profile_to_keywords,
    profile_to_preferences,
)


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

# Cuántas fuentes se consultan a la vez (educado con los servidores).
MAX_CONCURRENT_SOURCES = 3

# Cortacircuitos: si una fuente falla N veces seguidas, se deja descansar.
BREAKER_FAILURES = 3
BREAKER_COOLDOWN_MINUTES = 30


def offer_fingerprint(offer: JobOffer) -> tuple[str, str, str]:
    """Clave para detectar la misma oferta publicada en fuentes distintas."""

    return (
        normalize(offer.company),
        normalize(offer.title),
        normalize(offer.location),
    )


def source_is_resting(db: Database, label: str) -> bool:
    """True si la fuente falló varias veces seguidas hace poco."""

    runs = db.recent_runs(label, BREAKER_FAILURES)

    if len(runs) < BREAKER_FAILURES or not all(r["error"] for r in runs):
        return False

    last = datetime.fromisoformat(runs[0]["started_at"])

    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)

    return datetime.now(timezone.utc) - last < timedelta(
        minutes=BREAKER_COOLDOWN_MINUTES
    )


async def collect_from_source(
    db: Database,
    source: JobSource,
    queries: list[str],
    limit: int,
) -> list[JobOffer]:
    """Consulta una fuente con todas las búsquedas.

    La descarga se reutiliza entre búsquedas (caché de la fuente). Si la
    fuente falla, no se insiste con el resto de búsquedas: el fallo es de
    la descarga, no de la palabra clave.
    """

    label = f"{source.name}:{getattr(source, 'company', '')}"

    if source_is_resting(db, label):
        logger.warning("Fuente en descanso por fallos seguidos: %s", label)
        return []

    found: list[JobOffer] = []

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

            if isinstance(error, SourceError):
                break

            continue

        db.finish_run(run_id, len(offers), 0)
        found.extend(offers)

    return found


async def collect_offers(
    db: Database,
    sources: list[JobSource],
    queries: list[str],
    limit: int,
) -> list[JobOffer]:
    """Consulta las fuentes en paralelo (limitado) y quita duplicados.

    Duplicados: mismo identificador, o misma empresa + título + ciudad
    publicada por una fuente distinta (dentro de una misma fuente puede
    haber puestos idénticos legítimos).
    """

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_SOURCES)

    async def guarded(source: JobSource) -> list[JobOffer]:

        async with semaphore:
            return await collect_from_source(db, source, queries, limit)

    results = await asyncio.gather(*(guarded(s) for s in sources))

    collected: dict[str, JobOffer] = {}
    fingerprints: dict[tuple[str, str, str], str] = {}

    for offers in results:

        for offer in offers:

            fingerprint = offer_fingerprint(offer)

            if offer.unique_id in collected:
                continue

            if fingerprints.get(fingerprint, offer.source) != offer.source:
                continue

            collected[offer.unique_id] = offer
            fingerprints.setdefault(fingerprint, offer.source)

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

def keywords_for_user(
    db: Database, user_id: int, default_keywords: dict
) -> dict:
    """Palabras clave del usuario: las de su perfil o las por defecto."""

    data = db.get_profile(user_id)

    if not data:
        return default_keywords

    return profile_to_keywords(ProfessionalProfile.from_dict(data))


def preferences_for_user(
    db: Database, user_id: int, default_preferences: dict
) -> dict:
    """Preferencias del usuario: las del CV sobre las por defecto."""

    data = db.get_profile(user_id)

    if not data:
        return default_preferences

    return profile_to_preferences(
        ProfessionalProfile.from_dict(data), default_preferences
    )


def pending_for_user(
    db: Database,
    user_id: int,
    mode: str,
    min_score: float,
    preferences: dict,
    keywords: dict,
) -> list[JobOffer]:
    """Ofertas guardadas que el usuario aún no ha visto.

    Las puntúa con las palabras clave del usuario, y excluye las ya
    enviadas, las que ya tienen feedback suyo y las que no encajan con
    su modo. Mejor puntuación primero.
    """

    offers = db.list_unseen(user_id)
    catalog = load_catalog()
    model = learn_user_model(db, user_id, catalog)

    for offer in offers:
        result = score_offer(offer, preferences, keywords)
        apply_learning(result, offer, model, catalog)
        offer.score = result.score

    return select_for_user(offers, mode, min_score, 10**9)


def count_pending(
    db: Database,
    user_ids,
    preferences: dict,
    default_keywords: dict,
    min_score: float,
) -> int:
    """Total de ofertas pendientes entre los usuarios indicados."""

    total = 0

    for user_id in user_ids:

        user_prefs = preferences_for_user(db, user_id, preferences)
        mode = db.get_search_mode(
            user_id, user_prefs.get("search_mode", "both")
        )

        total += len(pending_for_user(
            db, user_id, mode, min_score, user_prefs,
            keywords_for_user(db, user_id, default_keywords),
        ))

    return total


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

    default_mode = preferences.get("search_mode", "both")
    user_keywords = {
        user: keywords_for_user(db, user, keywords) for user in user_ids
    }
    user_preferences = {
        user: preferences_for_user(db, user, preferences)
        for user in user_ids
    }

    def pending(user_id: int) -> list[JobOffer]:
        user_prefs = user_preferences[user_id]
        mode = db.get_search_mode(
            user_id, user_prefs.get("search_mode", "both")
        )
        return pending_for_user(
            db, user_id, mode, min_score, user_prefs,
            user_keywords[user_id],
        )

    searched = None

    if any(len(pending(user)) < batch_size for user in user_ids):

        queries: list[str] = []

        for user_kw in list(user_keywords.values()) or [keywords]:

            for query in user_kw["search_queries"]:

                if query.lower() not in (q.lower() for q in queries):
                    queries.append(query)

        merged = {
            **keywords,
            "search_queries": queries or keywords["search_queries"],
        }

        searched = len(
            await run_cycle(db, sources, preferences, merged)
        )

    return searched, {
        user: pending(user)[:batch_size] for user in user_ids
    }