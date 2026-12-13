
from abc import ABC, abstractmethod
import time

from engibot.models import JobOffer


# ==================================================
# EXCEPCIONES DE LAS FUENTES
# ==================================================

class SourceError(Exception):
    """Error durante la consulta de una fuente de empleo."""

    pass


# ==================================================
# INTERFAZ COMÚN DE LAS FUENTES
# ==================================================

# Una descarga se reutiliza este tiempo: varias consultas a la misma
# empresa en un ciclo hacen una sola petición.
CACHE_SECONDS = 300

class JobSource(ABC):
    """Clase base para todos los conectores de empleo."""

    async def download(
        self,
        url: str,
        params: dict | None,
        label: str,
    ):
        """Descarga un JSON (con reintentos) y lo guarda en caché."""

        from engibot.sources.http import fetch_json

        cache = self.__dict__.setdefault("_cache", {})
        key = (url, tuple(sorted((params or {}).items())))
        hit = cache.get(key)

        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]

        data = await fetch_json(url, params, label)
        cache[key] = (time.monotonic(), data)

        return data

    @property
    @abstractmethod
    def name(self) -> str:
        """Devuelve el nombre de la fuente."""

        pass


    @abstractmethod
    async def search(
        self,
        keywords: str,
        location: str = "",
        limit: int = 20
    ) -> list[JobOffer]:
        """Busca ofertas y devuelve resultados normalizados."""

        pass


    def validate_search(
        self,
        keywords: str,
        limit: int
    ):
        """Valida los parámetros de búsqueda."""

        if not keywords.strip():
            raise ValueError(
                "Las palabras clave no pueden estar vacías."
            )

        if limit <= 0:
            raise ValueError(
                "El límite de resultados debe ser positivo."
            )


    def __str__(self) -> str:
        """Representación textual del conector."""

        return self.name
