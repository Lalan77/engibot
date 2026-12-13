
import logging
import asyncio

from telegram import (
    BotCommand,
    BotCommandScopeChat,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    MenuButtonCommands,
    Update,
)

from telegram.error import TelegramError

from telegram.ext import (
    Application,
    CallbackQueryHandler,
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
from engibot.models import JobOffer
from engibot.export import rows_to_csv
from engibot.preferences import load_keywords, load_preferences
from engibot.learning import (
    REASONS,
    apply_learning,
    describe_model,
    learn_user_model,
)
from engibot.scoring import score_offer
from engibot.search import build_sources, count_pending, keywords_for_user, load_companies, prepare_batches, preferences_for_user, pending_for_user
from engibot.cv import MAX_CV_BYTES, CVError, extract_text
from engibot.profile import (
    ProfessionalProfile,
    extract_profile,
    load_catalog,
)
from engibot.questionnaire import (
    apply_to_profile,
    handle as quiz_handle,
    render as quiz_render,
    set_location_text,
    start_state,
)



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
        "/modo - Elegir prácticas, trabajo o ambos\n"
        "/buscar - Lanzar una búsqueda ahora\n"
        "/reset - Reiniciar el bot\n"
        "/perfil - Ver mi perfil\n"
        "/cuestionario - Ajustar tipo de oferta, áreas y ciudad\n"
        "/aprendizaje - Ver lo que he aprendido de tu feedback\n"
        "/ofertas - Ver las mejores ofertas pendientes\n"
        "/candidaturas - Ver tus candidaturas\n"
        "/estadisticas - Ver tus estadísticas\n"
        "/exportar - Descargar tus ofertas en CSV\n\n"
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


    jobs = context.application.job_queue.get_jobs_by_name(
        "busqueda_periodica"
    )
    next_run = (
        jobs[0].next_t.astimezone().strftime("%d/%m %H:%M")
        if jobs and jobs[0].next_t else "no programada"
    )

    sources = ", ".join(
        f"{name}: {count}"
        for name, count in stats["offers_by_source"].items()
    ) or "ninguna"

    await update.effective_message.reply_text(
        "📊 ESTADO DE ENGIBOT\n\n"
        f"Versión: {__version__}\n"
        "Telegram: Conectado ✅\n"
        "Base de datos: Conectada ✅\n"
        "Fuentes de empleo: Greenhouse, Lever\n"
        f"Búsqueda autónoma: Activa ✅ (cada {SEARCH_INTERVAL_HOURS} h, "
        "contadas desde que arrancó el bot)\n"
        f"Próxima búsqueda automática: {next_run}\n\n"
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
# CICLO AUTÓNOMO
# ==================================================

MAX_NOTIFICATIONS_PER_CYCLE = 10

FEEDBACK_CODES = {"s": "saved", "d": "discarded", "a": "applied"}

FEEDBACK_MESSAGES = {
    "saved": "⭐ Guardada",
    "discarded": "🚫 Descartada",
    "applied": "📨 Candidatura registrada",
}


def offer_keyboard(offer: JobOffer) -> InlineKeyboardMarkup:
    """Botones de feedback de una oferta."""

    prefix = offer.unique_id[:32]

    return InlineKeyboardMarkup([[
        InlineKeyboardButton("⭐ Guardar", callback_data=f"fb:s:{prefix}"),
        InlineKeyboardButton("🚫 Descartar", callback_data=f"fb:d:{prefix}"),
        InlineKeyboardButton("📨 Candidatura", callback_data=f"fb:a:{prefix}"),
    ]])


def offer_message(
    offer: JobOffer,
    preferences: dict,
    keywords: dict,
    model=None,
    catalog: dict | None = None,
) -> str:
    """Texto de notificación con la explicación."""

    result = score_offer(offer, preferences, keywords)

    if model:
        apply_learning(result, offer, model, catalog or load_catalog())

    return (
        f"🔔 NUEVA OPORTUNIDAD\n\n{offer.summary()}\n\n"
        f"¿Por qué? (nota {result.score:g}/100)\n{result.explanation()}"
    )[:4000]


async def run_search(
    application: Application,
) -> tuple[int | None, int, int]:
    """Ejecuta un ciclo. Devuelve (nuevas o None, enviadas, pendientes)."""

    data = application.bot_data

    async with data["search_lock"]:

        db = data["db"]
        preferences = load_preferences()
        keywords = load_keywords()
        sources = build_sources(load_companies())

        searched, batches = await prepare_batches(
            db, sources, preferences, keywords,
            TELEGRAM_ALLOWED_USER_IDS,
            MINIMUM_SCORE,
            MAX_NOTIFICATIONS_PER_CYCLE,
        )

        sent = 0

        catalog = load_catalog()

        for user_id, offers in batches.items():

            model = learn_user_model(db, user_id, catalog)

            for offer in offers:

                try:
                    await application.bot.send_message(
                        chat_id=user_id,
                        text=offer_message(
                            offer,
                            preferences_for_user(db, user_id, preferences),
                            keywords_for_user(db, user_id, keywords),
                            model,
                            catalog,
                        ),
                        reply_markup=offer_keyboard(offer),
                        link_preview_options=LinkPreviewOptions(
                            is_disabled=True
                        ),
                    )

                except TelegramError as error:
                    logger.warning(
                        "No se pudo notificar: %s", type(error).__name__
                    )
                    continue

                db.mark_sent(user_id, offer.unique_id)
                sent += 1

        remaining = count_pending(db, TELEGRAM_ALLOWED_USER_IDS, preferences, keywords, MINIMUM_SCORE)

        logger.info(
            "Ciclo completado | Nuevas: %s | Enviadas: %d | Pendientes: %d",
            searched, sent, remaining,
        )

        return searched, sent, remaining


async def search_job(context: ContextTypes.DEFAULT_TYPE):
    """Tarea periódica del robot."""

    try:
        await run_search(context.application)

    except Exception as error:
        logger.error(
            "Error en la búsqueda periódica: %s", type(error).__name__
        )


async def search_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Lanza una búsqueda inmediata (/buscar)."""

    if not await check_access(update):
        return

    if context.application.bot_data["search_lock"].locked():
        await update.effective_message.reply_text(
            "⏳ Ya hay una búsqueda en curso."
        )
        return

    await update.effective_message.reply_text(
        "🔎 Buscando oportunidades... Te aviso al terminar."
    )

    chat_id = update.effective_chat.id
    application = context.application

    async def task():

        try:
            new, sent, remaining = await run_search(application)
            searched = (
                f"Ofertas nuevas encontradas: {new}"
                if new is not None
                else "No hizo falta buscar: tenías ofertas pendientes"
            )
            text = (
                "✅ Búsqueda terminada.\n"
                f"{searched}\n"
                f"Notificaciones enviadas: {sent}\n"
                f"Pendientes por ver: {remaining}"
            )

        except Exception as error:
            logger.error("Error en /buscar: %s", type(error).__name__)
            text = "⚠️ La búsqueda ha fallado. Revisa los registros."

        await application.bot.send_message(chat_id=chat_id, text=text)

    application.create_task(task())


async def feedback_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Gestiona los botones Guardar, Descartar y Candidatura."""

    query = update.callback_query

    if not is_authorized(update):
        await query.answer()
        return

    _, code, prefix = query.data.split(":")
    state = FEEDBACK_CODES[code]

    db = context.application.bot_data["db"]
    offer_id = db.find_offer_id(prefix)

    if offer_id is None:
        await query.answer("Oferta no encontrada.", show_alert=True)
        return

    db.set_feedback(update.effective_user.id, offer_id, state)

    await query.answer(FEEDBACK_MESSAGES[state])

    if state == "discarded":
        # Preguntar el motivo permite aprender qué falla de la oferta.
        await query.edit_message_reply_markup(
            reply_markup=reason_keyboard(prefix)
        )
        return

    await query.edit_message_reply_markup(reply_markup=None)


REASON_LABELS = {
    "l": "📍 Ubicación",
    "t": "🧩 Tema",
    "c": "🏢 Empresa",
    "n": "🎓 Nivel",
    "x": "Sin motivo",
}


def reason_keyboard(prefix: str) -> InlineKeyboardMarkup:
    """Botones para indicar por qué se descarta una oferta."""

    buttons = [
        InlineKeyboardButton(label, callback_data=f"fr:{code}:{prefix}")
        for code, label in REASON_LABELS.items()
    ]

    return InlineKeyboardMarkup([buttons[:3], buttons[3:]])


async def reason_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Guarda el motivo por el que se descartó una oferta."""

    query = update.callback_query

    if not is_authorized(update):
        await query.answer()
        return

    _, code, prefix = query.data.split(":")

    db = context.application.bot_data["db"]
    offer_id = db.find_offer_id(prefix)

    if offer_id is None or db.get_feedback(
        update.effective_user.id, offer_id
    ) != "discarded":
        await query.answer("Oferta no encontrada.", show_alert=True)
        return

    db.set_feedback_reason(update.effective_user.id, offer_id, REASONS[code])

    await query.answer("Anotado, lo tendré en cuenta")
    await query.edit_message_reply_markup(reply_markup=None)


async def learning_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra lo que el bot ha aprendido del feedback del usuario."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    model = learn_user_model(db, update.effective_user.id, load_catalog())

    await update.effective_message.reply_text(describe_model(model))

# ==================================================
# SEGUIMIENTO: /candidaturas /ofertas /estadisticas /exportar
# ==================================================

REASON_NAMES = {
    "location": "ubicación", "topic": "tema", "company": "empresa",
    "level": "nivel", "none": "sin motivo",
}


async def applications_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Lista las candidaturas registradas."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    rows = [
        r for r in db.export_rows(update.effective_user.id)
        if r["state"] == "applied"
    ]

    if not rows:
        await update.effective_message.reply_text(
            "No tienes candidaturas registradas. Pulsa 📨 Candidatura "
            "en una oferta cuando te presentes."
        )
        return

    lines = [
        f"• {r['title']} — {r['company'] or 'empresa no indicada'}\n"
        f"  {r['feedback_at'][:10]} | {r['url']}"
        for r in rows
    ]

    await update.effective_message.reply_text(
        f"📨 CANDIDATURAS ({len(rows)})\n\n" + "\n".join(lines)[:3900],
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def offers_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra las mejores ofertas pendientes sin gastar una búsqueda."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    user_id = update.effective_user.id
    preferences = preferences_for_user(db, user_id, load_preferences())
    keywords = keywords_for_user(db, user_id, load_keywords())
    mode = db.get_search_mode(
        user_id, preferences.get("search_mode", "both")
    )

    pending = pending_for_user(
        db, user_id, mode, MINIMUM_SCORE, preferences, keywords
    )

    if not pending:
        await update.effective_message.reply_text(
            "No hay ofertas pendientes por encima de tu puntuación "
            f"mínima ({MINIMUM_SCORE}). Prueba con /buscar."
        )
        return

    lines = [
        f"• {o.score:.0f} | {o.title} — {o.company or 'empresa no indicada'} "
        f"({o.location or 'sin ubicación'})\n  {o.url}"
        for o in pending[:5]
    ]

    await update.effective_message.reply_text(
        f"📋 MEJORES OFERTAS PENDIENTES (5 de {len(pending)})\n\n"
        + "\n".join(lines)
        + "\n\nSe te enviarán con botones en la próxima búsqueda "
        "(o con /buscar).",
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )


async def stats_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Estadísticas personales de uso."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    user_id = update.effective_user.id
    stats = db.user_stats(user_id)
    states = stats["states"]
    average = stats["average_score"]

    preferences = preferences_for_user(db, user_id, load_preferences())
    pending = count_pending(
        db, [user_id], preferences, load_keywords(), MINIMUM_SCORE
    )

    def mean(state: str) -> str:
        return f"{average[state]:.0f}" if state in average else "-"

    reasons = ", ".join(
        f"{REASON_NAMES.get(reason, reason)} {count}"
        for reason, count in sorted(
            stats["reasons"].items(), key=lambda item: -item[1]
        )
    ) or "ninguno todavía"

    await update.effective_message.reply_text(
        "📈 TUS ESTADÍSTICAS\n\n"
        f"Ofertas que te he enviado: {stats['notified']}\n"
        f"Pendientes por ver: {pending}\n\n"
        f"⭐ Guardadas: {states.get('saved', 0)}\n"
        f"📨 Candidaturas: {states.get('applied', 0)}\n"
        f"🚫 Descartadas: {states.get('discarded', 0)}\n"
        f"Motivos de descarte: {reasons}\n\n"
        "Nota media — guardadas: "
        f"{mean('saved')} | candidaturas: {mean('applied')} | "
        f"descartadas: {mean('discarded')}\n\n"
        "Para ver lo que he aprendido de ti: /aprendizaje."
    )


async def export_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Envía un CSV con tus ofertas guardadas, descartadas y postuladas."""

    if not await check_access(update):
        return

    db = context.application.bot_data["db"]
    rows = db.export_rows(update.effective_user.id)

    if not rows:
        await update.effective_message.reply_text(
            "Todavía no hay nada que exportar: guarda, descarta o "
            "marca alguna oferta."
        )
        return

    await update.effective_message.reply_document(
        document=rows_to_csv(rows),
        filename="engibot_ofertas.csv",
        caption=f"📤 {len(rows)} ofertas con tu feedback.",
    )



# ==================================================
# COMANDO /perfil
# ==================================================

async def profile_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra el perfil guardado del usuario."""

    if not await check_access(update):
        return

    data = context.application.bot_data["db"].get_profile(
        update.effective_user.id
    )

    if not data:
        await update.effective_message.reply_text(
            "Todavía no tienes perfil. Envíame tu CV (PDF o .docx) como "
            "documento y lo crearé."
        )
        return

    await update.effective_message.reply_text(
        ProfessionalProfile.from_dict(data).summary()
    )

# ==================================================
# REINICIO DEL BOT (/reset)
# ==================================================

RESET_TEXTS = {
    "user": (
        "🧹 REINICIAR MI SEGUIMIENTO\n\n"
        "Se borrará: tu feedback (guardadas, descartadas y candidaturas), "
        "el registro de ofertas que ya te envié, tu modo de búsqueda y el "
        "perfil de tu CV.\n\n"
        "Se conservan las ofertas almacenadas (se volverán a puntuar y a "
        "enviar desde cero)."
    ),
    "all": (
        "🗑 BORRAR TODO\n\n"
        "Se vaciará la base de datos completa: todas las ofertas, el "
        "feedback y los ajustes de todos los usuarios, y el historial de "
        "búsquedas.\n\n"
        "El bot empezará de cero y volverá a buscar en las fuentes."
    ),
}


async def reset_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Muestra las opciones de reinicio."""

    if not await check_access(update):
        return

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "🧹 Reiniciar mi seguimiento", callback_data="rs:ask:user"
        )],
        [InlineKeyboardButton(
            "🗑 Borrar TODO", callback_data="rs:ask:all"
        )],
        [InlineKeyboardButton("Cancelar", callback_data="rs:no")],
    ])

    await update.effective_message.reply_text(
        "♻️ REINICIAR ENGIBOT\n\n"
        "Elige qué quieres borrar. Te pediré confirmación antes de "
        "hacer nada.",
        reply_markup=keyboard,
    )


async def reset_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Gestiona los botones de /reset (pide confirmación y ejecuta)."""

    query = update.callback_query

    if not is_authorized(update):
        await query.answer()
        return

    parts = query.data.split(":")
    action = parts[1]

    if action == "no":
        await query.answer()
        await query.edit_message_text(
            "Operación cancelada. No se ha borrado nada."
        )
        return

    scope = parts[2]

    if action == "ask":
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "✅ Sí, borrar", callback_data=f"rs:do:{scope}"
            ),
            InlineKeyboardButton("Cancelar", callback_data="rs:no"),
        ]])

        await query.answer()
        await query.edit_message_text(
            RESET_TEXTS[scope]
            + "\n\n⚠️ Esta acción no se puede deshacer. ¿Confirmas?",
            reply_markup=keyboard,
        )
        return

    # action == "do"
    data = context.application.bot_data
    lock = data["search_lock"]

    if lock.locked():
        await query.answer(
            "Hay una búsqueda en curso. Inténtalo en unos minutos.",
            show_alert=True,
        )
        return

    user_id = update.effective_user.id

    async with lock:

        if scope == "all":
            deleted = data["db"].reset_all()
        else:
            deleted = data["db"].reset_user(user_id)

    context.user_data.clear()

    logger.warning(
        "Reinicio '%s' ejecutado por %s: %s", scope, user_id, deleted
    )

    await query.answer("Hecho")
    await query.edit_message_text(
        "✅ Reinicio completado.\n"
        + "\n".join(f"{table}: {count}" for table, count in deleted.items())
        + "\n\nUsa /buscar para empezar de nuevo."
    )


async def cv_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Recibe un currículum (PDF o DOCX) y extrae su texto."""

    if not await check_access(update):
        return

    message = update.effective_message
    document = message.document

    if document.file_size and document.file_size > MAX_CV_BYTES:
        await message.reply_text(
            "⚠️ El archivo supera el límite de 5 MB."
        )
        return

    await message.reply_text("📄 CV recibido. Analizándolo...")

    try:
        file = await document.get_file()
        data = bytes(await file.download_as_bytearray())
        text = await asyncio.to_thread(extract_text, data)

    except CVError as error:
        await message.reply_text(f"⚠️ {error}")
        return

    except TelegramError as error:
        logger.warning(
            "Error descargando el CV: %s", type(error).__name__
        )
        await message.reply_text(
            "⚠️ No he podido descargar el archivo. Inténtalo de nuevo."
        )
        return

    profile = extract_profile(text)

    context.application.bot_data["db"].save_profile(
        update.effective_user.id, profile.to_dict()
    )

    logger.info(
        "CV leído para el usuario %s: %d caracteres, %d tecnologías",
        update.effective_user.id, len(text), len(profile.technologies),
    )

    extra = ""

    if profile.warnings:
        extra += "\n\n⚠️ " + "\n⚠️ ".join(profile.warnings)

    if profile.missing:
        extra += (
            "\n\n❓ No he podido detectar: "
            + ", ".join(profile.missing)
        )

    await message.reply_text(
        profile.summary() + extra
        + "\n\n💾 Perfil guardado: lo usaré para tus búsquedas. "
        "Consúltalo con /perfil o ajústalo con /cuestionario."
    )

# ==================================================
# CUESTIONARIO (/cuestionario)
# ==================================================

def quiz_keyboard(rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=data)
         for label, data in row]
        for row in rows
    ])


async def quiz_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Inicia el cuestionario, precargado con el perfil si existe."""

    if not await check_access(update):
        return

    data = context.application.bot_data["db"].get_profile(
        update.effective_user.id
    )
    profile = (
        ProfessionalProfile.from_dict(data) if data
        else ProfessionalProfile()
    )

    state = start_state(profile)
    context.user_data["quiz"] = state

    text, rows = quiz_render(state, load_catalog())

    await update.effective_message.reply_text(
        text, reply_markup=quiz_keyboard(rows)
    )


async def quiz_callback(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Procesa los botones del cuestionario."""

    query = update.callback_query

    if not is_authorized(update):
        await query.answer()
        return

    state = context.user_data.get("quiz")

    if state is None:
        await query.answer("Cuestionario caducado. Usa /cuestionario.")
        await query.edit_message_reply_markup(reply_markup=None)
        return

    catalog = load_catalog()
    state, action = quiz_handle(state, query.data, catalog)

    if action == "cancel":
        context.user_data.pop("quiz", None)
        await query.answer()
        await query.edit_message_text("Cuestionario cancelado.")
        return

    if action == "save":
        db = context.application.bot_data["db"]
        user_id = update.effective_user.id
        data = db.get_profile(user_id)
        profile = (
            ProfessionalProfile.from_dict(data) if data
            else ProfessionalProfile()
        )
        db.save_profile(user_id, apply_to_profile(profile, state).to_dict())
        context.user_data.pop("quiz", None)
        await query.answer("Guardado")
        await query.edit_message_text(
            "💾 Preferencias guardadas. Úsalas con /buscar.\n\n"
            + profile.summary()
        )
        return

    context.user_data["quiz"] = state
    text, rows = quiz_render(state, catalog)

    await query.answer()
    await query.edit_message_text(
        text, reply_markup=quiz_keyboard(rows)
    )


async def quiz_text_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    """Recibe la ciudad escrita, solo si el cuestionario la está pidiendo."""

    state = context.user_data.get("quiz")

    if not state or not state.get("awaiting_text"):
        return

    if not await check_access(update):
        return

    new_state = set_location_text(state, update.effective_message.text or "")

    if new_state is None:
        await update.effective_message.reply_text(
            "⚠️ Escribe solo el nombre de la ciudad (máx. 60 letras)."
        )
        return

    context.user_data["quiz"] = new_state
    text, rows = quiz_render(new_state, load_catalog())

    await update.effective_message.reply_text(
        text, reply_markup=quiz_keyboard(rows)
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
        BotCommand("buscar", "Buscar ahora"),
        BotCommand("reset", "Reiniciar el bot"),
        BotCommand("perfil", "Ver mi perfil"),
        BotCommand("cuestionario", "Ajustar mis preferencias"),
        BotCommand("aprendizaje", "Lo que he aprendido de ti"),
        BotCommand("ofertas", "Mejores ofertas pendientes"),
        BotCommand("candidaturas", "Mis candidaturas"),
        BotCommand("estadisticas", "Mis estadísticas"),
        BotCommand("exportar", "Exportar a CSV"),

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

    application.bot_data["search_lock"] = asyncio.Lock()

    application.job_queue.run_repeating(
        search_job,
        interval=SEARCH_INTERVAL_HOURS * 3600,
        first=SEARCH_INTERVAL_HOURS * 3600,
        name="busqueda_periodica",
    )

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
        CommandHandler("buscar", search_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            feedback_callback,
            pattern=r"^fb:[sda]:[0-9a-f]{32}$",
        )
    )

    application.add_handler(
        MessageHandler(filters.Document.ALL, cv_handler)
    )

    application.add_handler(
        CommandHandler("reset", reset_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            reset_callback,
            pattern=r"^rs:(ask:(user|all)|do:(user|all)|no)$",
        )
    )

    application.add_handler(
        CommandHandler("cuestionario", quiz_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            quiz_callback,
            pattern=r"^q:[a-z]{1,2}(:[a-z0-9]{1,4})?$",
        )
    )

    application.add_handler(
        CommandHandler("perfil", profile_command)
    )

    application.add_handler(
        CommandHandler("aprendizaje", learning_command)
    )

    application.add_handler(
        CommandHandler("candidaturas", applications_command)
    )

    application.add_handler(
        CommandHandler("ofertas", offers_command)
    )

    application.add_handler(
        CommandHandler("estadisticas", stats_command)
    )

    application.add_handler(
        CommandHandler("exportar", export_command)
    )

    application.add_handler(
        CallbackQueryHandler(
            reason_callback,
            pattern=r"^fr:[ltcnx]:[0-9a-f]{32}$",
        )
    )

    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, quiz_text_handler)
    )

    application.add_handler(
        MessageHandler(
            filters.COMMAND,
            unknown_command
        )
    )

    application.add_error_handler(error_handler)

    return application
