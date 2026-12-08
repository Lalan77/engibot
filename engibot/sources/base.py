
from abc import ABC, abstractmethod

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

class JobSource(ABC):
    """Clase base para todos los conectores de empleo."""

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
