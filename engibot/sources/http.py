import asyncio
import logging
import random

import httpx

from engibot import __version__
from engibot.sources.base import SourceError


logger = logging.getLogger(__name__)


# Cliente educado: se identifica, tiene tiempo máximo y reintenta solo
# los fallos que pueden ser pasajeros.
USER_AGENT = f"EngiBot/{__version__} (educational project)"
TIMEOUT_SECONDS = 20.0
MAX_ATTEMPTS = 3
BASE_DELAY_SECONDS = 1.0
MAX_DELAY_SECONDS = 30.0

# 4xx como 404 o 403 no se reintentan: repetir no lo arregla.
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}


async def pause(seconds: float):
    """Espera (aparte para poder sustituirla en los tests)."""

    await asyncio.sleep(seconds)


def retry_delay(attempt: int, retry_after: str | None = None) -> float:
    """Espera antes del siguiente intento: exponencial con algo de azar.

    Si el servidor indica "Retry-After" en segundos, se respeta (con tope).
    """

    if retry_after:

        try:
            return min(max(float(retry_after), 0.0), MAX_DELAY_SECONDS)

        except ValueError:
            pass

    delay = min(BASE_DELAY_SECONDS * 2 ** attempt, MAX_DELAY_SECONDS)

    return delay * (0.5 + random.random() / 2)


async def fetch_json(
    url: str,
    params: dict | None = None,
    label: str = "",
    *,
    attempts: int = MAX_ATTEMPTS,
):
    """Descarga un JSON con reintentos y espera exponencial."""

    last_error: SourceError | None = None

    for attempt in range(attempts):

        delay = 0.0

        try:

            async with httpx.AsyncClient(
                timeout=TIMEOUT_SECONDS,
                headers={"User-Agent": USER_AGENT},
            ) as client:

                response = await client.get(url, params=params)

                response.raise_for_status()

                return response.json()

        except httpx.HTTPStatusError as error:

            status = error.response.status_code

            last_error = SourceError(f"{label}. Error HTTP {status}.")

            if status not in RETRY_STATUS:
                raise last_error from error

            delay = retry_delay(
                attempt, error.response.headers.get("Retry-After")
            )

        except httpx.TransportError as error:

            last_error = SourceError(
                f"Error consultando {label}. {type(error).__name__}"
            )

            delay = retry_delay(attempt)

        except (httpx.HTTPError, ValueError) as error:

            raise SourceError(
                f"Error consultando {label}. {type(error).__name__}"
            ) from error

        if attempt < attempts - 1:

            logger.warning(
                "Reintento %d/%d de %s en %.1f s",
                attempt + 1, attempts - 1, label, delay,
            )

            await pause(delay)

    raise last_error