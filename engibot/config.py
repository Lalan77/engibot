
import os
from pathlib import Path

from dotenv import load_dotenv


# ==================================================
# DIRECTORIOS DEL PROYECTO
# ==================================================

BASE_DIR = Path(__file__).resolve().parent.parent

RESOURCE_DIR = BASE_DIR / "resource"
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"

ENV_FILE = BASE_DIR / ".env"

DATABASE_FILE = DATA_DIR / "engibot.db"
LOG_FILE = LOG_DIR / "engibot.log"


# ==================================================
# VARIABLES DE ENTORNO
# ==================================================

load_dotenv(ENV_FILE)


# ==================================================
# CONFIGURACIÓN DE TELEGRAM
# ==================================================

TELEGRAM_BOT_TOKEN = os.getenv(
    "TELEGRAM_BOT_TOKEN", ""
).strip()

TELEGRAM_ALLOWED_USER_IDS = {
    int(user_id.strip())
    for user_id in os.getenv(
        "TELEGRAM_ALLOWED_USER_IDS", ""
    ).split(",")
    if user_id.strip()
}


# ==================================================
# CONFIGURACIÓN DEL ROBOT
# ==================================================

SEARCH_INTERVAL_HOURS = int(
    os.getenv("SEARCH_INTERVAL_HOURS", "6")
)

MINIMUM_SCORE = int(
    os.getenv("MINIMUM_SCORE", "70")
)


# ==================================================
# FUNCIONES DE CONFIGURACIÓN
# ==================================================

def initialize_directories():
    """Crea los directorios locales necesarios."""

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def validate_config():
    """Comprueba que la configuración es válida."""

    if not TELEGRAM_BOT_TOKEN:
        raise ValueError(
            "No se ha configurado TELEGRAM_BOT_TOKEN."
        )

    if SEARCH_INTERVAL_HOURS <= 0:
        raise ValueError(
            "El intervalo de búsqueda debe ser positivo."
        )

    if not 0 <= MINIMUM_SCORE <= 100:
        raise ValueError(
            "MINIMUM_SCORE debe estar entre 0 y 100."
        )