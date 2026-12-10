
import logging

from engibot import __version__

from engibot.config import (
    LOG_FILE,
    initialize_directories,
    validate_config,
)

from engibot.bot import create_application


# ==================================================
# CONFIGURACIÓN DEL SISTEMA DE REGISTROS
# ==================================================

def configure_logging():
    """Configura los registros de actividad."""

    logging.basicConfig(
        level=logging.INFO,
        format=(
            "%(asctime)s | "
            "%(levelname)s | "
            "%(name)s | "
            "%(message)s"
        ),
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(
                LOG_FILE,
                encoding="utf-8"
            ),
        ],
    )

    # Evitar registrar URLs que puedan contener el token
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# ==================================================
# PROGRAMA PRINCIPAL
# ==================================================

def main():
    """Punto de entrada principal de EngiBot."""

    initialize_directories()
    configure_logging()

    logger = logging.getLogger(__name__)

    print("=" * 60)
    print("                      ENGIBOT")
    print("          Engineering Opportunity Bot")
    print("=" * 60)
    print(f"Versión: {__version__}")
    print("=" * 60)

    try:
        validate_config()

        application = create_application()

        logger.info("Iniciando EngiBot...")
        logger.info("Esperando mensajes de Telegram.")

        application.run_polling(
            allowed_updates=["message", "callback_query"]
        )

    except ValueError as error:
        logger.error(
            "Error de configuración: %s",
            error
        )
        raise SystemExit(1)

    except Exception as error:
        logger.error(
            "Error de ejecución: %s",
            type(error).__name__
        )
        raise SystemExit(1)

    finally:
        logger.info("EngiBot detenido.")


if __name__ == "__main__":
    main()
