
import logging

from telegram import (
    BotCommand,
    BotCommandScopeChat,
    MenuButtonCommands,
    Update,
)

from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from engibot import __version__

from engibot.config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_ALLOWED_USER_IDS,
    SEARCH_INTERVAL_HOURS,
    MINIMUM_SCORE,
    DATABASE_FILE,
)

from engibot.database import Database
from engibot.preferences import load_preferences


logger = logging.getLogger(__name__)


# ==================================================
# CONTROL DE ACCESO
# ==================================================

def is_authorized(update: Update) -> bool:
    """Comprueba si el usuario tiene acceso."""

    user = update.effective_user
    chat = update.effective_chat

    if user is None or chat is None:
        return False

    return (
        chat.type == "private"
        and user.id in TELEGRAM_ALLOWED_USER_IDS
    )


async def check_access(update: Update) -> bool:
    """Comprueba el acceso del usuario y registra su actividad."""

    user = update.effective_user
    message = update.effective_message
    chat = update.effective_chat

    if is_authorized(update):

        command = (
            message.text.split()[0]
            if message and message.text
            else "Sin comando"
        )

        logger.info(
            "Comando %s ejecutado por %s",
            command,
            user.id
        )

        return True

    if user:
        logger.warning(
            "Intento de acceso no autorizado. User ID: %s",
            user.id
        )

    if message and chat and chat.type == "private":
        await message.reply_text(
            "No tienes autorización para utilizar EngiBot."
        )

    return False


# ==================================================
# COMANDO /start
# ==================================================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Mensaje de bienvenida."""

    if not await check_access(update):
        return

    user = update.effective_user

    await update.effective_message.reply_text(
        f"👋 ¡Bienvenido a EngiBot, {user.first_name}!\n\n"
        "🤖 Engineering Opportunity Bot\n\n"
        "Soy un robot software autónomo diseñado para "
        "buscar, clasificar y realizar un seguimiento "
        "de oportunidades de empleo y prácticas "
        "en ingeniería.\n\n"
        "Utiliza /help para consultar los comandos "
        "disponibles."
    )


# ==================================================
# COMANDO /help
# ==================================================

async def help_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra los comandos disponibles."""

    if not await check_access(update):
        return

    await update.effective_message.reply_text(
        "📋 COMANDOS DE ENGIBOT\n\n"
        "/start - Iniciar EngiBot\n"
        "/help - Mostrar los comandos disponibles\n"
        "/estado - Consultar el estado del robot\n"
        "/guardadas - Ver ofertas guardadas\n"
        "/modo - Elegir prácticas, trabajo o ambos\n\n"
        "Actualmente EngiBot está en desarrollo."
    )


# ==================================================
# COMANDO /estado
# ==================================================

async def status(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra el estado actual de EngiBot."""

    if not await check_access(update):
        return

    stats = context.application.bot_data["db"].stats()

    sources = ", ".join(
        f"{name}: {count}"
        for name, count in stats["offers_by_source"].items()
    ) or "ninguna"

    await update.effective_message.reply_text(
        "📊 ESTADO DE ENGIBOT\n\n"
        f"Versión: {__version__}\n"
        "Telegram: Conectado ✅\n"
        "Base de datos: Conectada ✅\n"
        "Fuentes de empleo: Pendientes\n"
        "Búsqueda autónoma: No activa\n\n"
        f"Ofertas almacenadas: {stats['offers']} ({sources})\n"
        f"Búsquedas realizadas: {stats['runs']} "
        f"(errores: {stats['errors']})\n\n"
        f"Intervalo previsto: {SEARCH_INTERVAL_HOURS} h\n"
        f"Puntuación mínima: {MINIMUM_SCORE}/100"
    )

# ==================================================
# COMANDO /guardadas
# ==================================================

async def saved_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Lista las ofertas guardadas por el usuario."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    offers = db.list_by_state(update.effective_user.id, "saved")

    if not offers:
        await update.effective_message.reply_text(
            "No tienes ofertas guardadas."
        )
        return

    text = "⭐ OFERTAS GUARDADAS\n\n" + "\n\n".join(
        offer.summary() for offer in offers
    )

    await update.effective_message.reply_text(text[:4000])

# ==================================================
# COMANDO /modo
# ==================================================

MODE_ALIASES = {
    "practicas": "internships",
    "prácticas": "internships",
    "becas": "internships",
    "trabajo": "jobs",
    "trabajos": "jobs",
    "ambos": "both",
}

MODE_LABELS = {
    "internships": "Prácticas y becas",
    "jobs": "Trabajos",
    "both": "Prácticas, becas y trabajos",
}


async def mode_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra o cambia el modo de búsqueda."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    user_id = update.effective_user.id
    default = load_preferences().get("search_mode", "both")

    if context.args:
        mode = MODE_ALIASES.get(context.args[0].lower())

        if mode is None:
            await update.effective_message.reply_text(
                "Modo no válido. Usa: /modo practicas, "
                "/modo trabajo o /modo ambos."
            )
            return

        db.set_search_mode(user_id, mode)

        await update.effective_message.reply_text(
            f"✅ Modo de búsqueda: {MODE_LABELS[mode]}"
        )
        return

    current = db.get_search_mode(user_id, default)

    await update.effective_message.reply_text(
        f"🔎 Modo actual: {MODE_LABELS[current]}\n\n"
        "Cámbialo con:\n"
        "/modo practicas - Solo prácticas y becas\n"
        "/modo trabajo - Solo trabajos\n"
        "/modo ambos - Todo"
    )

# ==================================================
# COMANDOS DESCONOCIDOS
# ==================================================

async def unknown_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Gestiona los comandos desconocidos."""

    if not await check_access(update):
        return

    await update.effective_message.reply_text(
        "⚠️ Comando desconocido.\n\n"
        "Utiliza /help para consultar los comandos "
        "disponibles."
    )


# ==================================================
# GESTIÓN DE ERRORES
# ==================================================

async def error_handler(
    update: object,
    context: ContextTypes.DEFAULT_TYPE
):
    """Registra los errores sin mostrar credenciales."""

    logger.error(
        "Error durante la ejecución de Telegram: %s",
        type(context.error).__name__
    )


# ==================================================
# CONFIGURACIÓN INICIAL
# ==================================================

async def post_init(application: Application):
    """Configura el menú de comandos de Telegram."""

    commands = [
        BotCommand("start", "Iniciar EngiBot"),
        BotCommand("help", "Mostrar ayuda"),
        BotCommand("estado", "Estado del robot"),
        BotCommand("guardadas", "Ofertas guardadas"),
        BotCommand("modo", "Modo de búsqueda"),
    ]

    await application.bot.set_my_commands(commands)

    await application.bot.set_chat_menu_button(
        menu_button = MenuButtonCommands()
    )

    for user_id in TELEGRAM_ALLOWED_USER_IDS:
        scope = BotCommandScopeChat(chat_id = user_id)

        await application.bot.set_my_commands(commands, scope = scope)
        await application.bot.set_chat_menu_button(chat_id = user_id,
                                                    menu_button = MenuButtonCommands())
        registered_commands = (await application.bot.get_my_commands(scope = scope))

        logger.info(
            "Comandos registrados en Telegram: %s",
            ", ".join(
                f"/{command.command}"
                for command in registered_commands
            )
        )

    logger.info("Bot conectado correctamente.")

async def post_shutdown(application: Application):
    """Cierra la base de datos al detener el bot."""

    application.bot_data["db"].close()
    logger.info("Base de datos cerrada.")


# ==================================================
# CREACIÓN DE LA APLICACIÓN
# ==================================================

def create_application() -> Application:
    """Crea y configura la aplicación de Telegram."""

    if not TELEGRAM_ALLOWED_USER_IDS:
        raise ValueError(
            "Debes configurar al menos un usuario autorizado."
        )

    application = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )

    application.bot_data["db"] = Database(DATABASE_FILE)

    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("estado", status)
    )

    application.add_handler(
        CommandHandler("guardadas", saved_command)
    )

    application.add_handler(
        CommandHandler("modo", mode_command)
    )

    application.add_handler(
        MessageHandler(
            filters.COMMAND,
            unknown_command
        )
    )

    application.add_error_handler(error_handler)

    return application
