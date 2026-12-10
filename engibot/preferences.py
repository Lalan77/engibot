
import json
from pathlib import Path

from engibot.config import RESOURCE_DIR
from engibot.models import SEARCH_MODES


# ==================================================
# ARCHIVOS DE CONFIGURACIÓN
# ==================================================

PREFERENCES_FILE = RESOURCE_DIR / "preferences.json"
KEYWORDS_FILE = RESOURCE_DIR / "keywords.json"


# ==================================================
# EXCEPCIONES
# ==================================================

class PreferencesError(Exception):
    """Error en la configuración de preferencias."""

    pass


# ==================================================
# LECTURA DE ARCHIVOS JSON
# ==================================================

def load_json(file_path: Path) -> dict:
    """Lee un archivo JSON y devuelve su contenido."""

    try:

        with file_path.open(
            mode="r",
            encoding="utf-8"
        ) as file:

            data = json.load(file)

    except OSError as error:

        raise PreferencesError(
            f"No se puede leer el archivo: {file_path.name}"
        ) from error

    except json.JSONDecodeError as error:

        raise PreferencesError(
            f"JSON incorrecto: {file_path.name}"
        ) from error

    if not isinstance(data, dict):

        raise PreferencesError(
            f"Formato incorrecto: {file_path.name}"
        )

    return data


# ==================================================
# VALIDACIÓN DE PREFERENCIAS
# ==================================================

def validate_preferences(preferences: dict):
    """Comprueba las preferencias del usuario."""

    required_fields = {
        "country",
        "country_code",
        "locations",
        "allow_remote",
        "allow_hybrid",
        "allow_on_site",
        "preferred_job_types",
        "languages",
        "max_results_per_source",
    }

    missing_fields = required_fields - preferences.keys()

    if missing_fields:

        raise PreferencesError(
            f"Campos obligatorios ausentes: {missing_fields}"
        )

    for field in ("country", "country_code"):

        value = preferences[field]

        if not isinstance(value, str) or not value.strip():

            raise PreferencesError(
                f"{field} debe ser un texto no vacío."
            )

    for field in (
        "locations",
        "preferred_job_types",
        "languages"
    ):

        values = preferences[field]

        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip()
            for value in values
        ):

            raise PreferencesError(
                f"{field} debe ser una lista de textos."
            )

    for field in (
        "allow_remote",
        "allow_hybrid",
        "allow_on_site"
    ):

        if not isinstance(preferences[field], bool):

            raise PreferencesError(
                f"{field} debe ser booleano."
            )

    if not any([
        preferences["allow_remote"],
        preferences["allow_hybrid"],
        preferences["allow_on_site"],
    ]):

        raise PreferencesError(
            "Debe permitirse alguna modalidad de trabajo."
        )

    mode = preferences.get("search_mode", "both")

    if mode not in SEARCH_MODES:

        raise PreferencesError(
            "search_mode debe ser uno de: "
            + ", ".join(SEARCH_MODES)
        )

    limit = preferences["max_results_per_source"]

    if type(limit) is not int or limit <= 0:

        raise PreferencesError(
            "El límite de resultados debe ser un entero positivo."
        )


# ==================================================
# VALIDACIÓN DE PALABRAS CLAVE
# ==================================================

def validate_keywords(keywords: dict):
    """Comprueba las palabras clave del usuario."""

    required_fields = {
        "search_queries",
        "preferred_areas",
        "preferred_technologies",
        "preferred_keywords",
        "excluded_keywords",
    }

    for field in required_fields:

        values = keywords.get(field)

        if not isinstance(values, list) or not all(
            isinstance(value, str) and value.strip()
            for value in values
        ):

            raise PreferencesError(
                f"{field} debe ser una lista de textos."
            )

    if not keywords["search_queries"]:

        raise PreferencesError(
            "Debe existir al menos una consulta de búsqueda."
        )


# ==================================================
# CARGA DE LA CONFIGURACIÓN
# ==================================================

def load_preferences() -> dict:
    """Carga las preferencias profesionales."""

    preferences = load_json(PREFERENCES_FILE)

    validate_preferences(preferences)

    return preferences


def load_keywords() -> dict:
    """Carga las palabras clave."""

    keywords = load_json(KEYWORDS_FILE)

    validate_keywords(keywords)

    return keywords
