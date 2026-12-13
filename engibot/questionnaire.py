"""Cuestionario interactivo para completar y confirmar el perfil.

Es una máquina de estados pequeña y sin dependencias de Telegram:
cada pulsación de botón llega como un texto "q:..." y se aplica sobre
un estado (un diccionario). Así se puede probar sin red.
"""

from engibot.profile import ProfessionalProfile

STEPS = ("seeking", "areas", "location", "confirm")

SEEKING_OPTIONS = {
    "i": ("Prácticas / becas", ["internship"]),
    "j": ("Empleo", ["job"]),
    "b": ("Ambos", ["internship", "job"]),
}

LOCATION_OPTIONS = ["Madrid", "Barcelona", "Valencia", "Bilbao"]
MAX_LOCATION_LENGTH = 60

PREFIX = "q"


def start_state(profile: ProfessionalProfile) -> dict:
    """Estado inicial, precargado con lo que ya se detectó del CV."""

    city = profile.location_hint.split(",")[0].strip()

    return {
        "step": "seeking",
        "seeking": list(profile.seeking),
        "areas": list(profile.focus_areas or profile.areas),
        "location": city,
        "strict": profile.strict_location,
        "awaiting_text": False,
    }


def area_names(catalog: dict) -> list[str]:
    return list(catalog["areas"])


def sanitize_location(text: str) -> str | None:
    """Limpia una ciudad escrita por el usuario (None si no es válida)."""

    city = " ".join(text.split())

    if not city or len(city) > MAX_LOCATION_LENGTH:
        return None

    if not all(c.isalpha() or c in " -.,'áéíóúüñÁÉÍÓÚÜÑ" for c in city):
        return None

    return city


def render(state: dict, catalog: dict) -> tuple[str, list[list[tuple[str, str]]]]:
    """Devuelve (texto, filas de botones (etiqueta, callback_data))."""

    step = state["step"]
    index = STEPS.index(step) + 1
    header = f"📋 CUESTIONARIO ({index}/{len(STEPS)})\n\n"
    nav_next = ("Omitir ⏭", f"{PREFIX}:n")
    nav_back = ("◀ Atrás", f"{PREFIX}:b")
    cancel = ("✖ Cancelar", f"{PREFIX}:x")

    if step == "seeking":
        rows = [
            [(("✅ " if state["seeking"] == value else "") + label,
              f"{PREFIX}:s:{key}")]
            for key, (label, value) in SEEKING_OPTIONS.items()
        ]
        rows.append([nav_next, cancel])
        return header + "¿Qué tipo de oportunidad buscas?", rows

    if step == "areas":
        names = area_names(catalog)
        buttons = [
            (("✅ " if name in state["areas"] else "▫ ") + name,
             f"{PREFIX}:a:{i}")
            for i, name in enumerate(names)
        ]
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
        rows.append([nav_back, ("Listo ➡", f"{PREFIX}:n")])
        rows.append([cancel])
        return (
            header + "¿Qué áreas te interesan? Marca las que quieras "
            "(las marcadas son las principales).", rows
        )

    if step == "location":
        options = list(LOCATION_OPTIONS)

        if state["location"] and state["location"] not in options:
            options.insert(0, state["location"])

        buttons = [
            (("✅ " if city == state["location"] else "") + city,
             f"{PREFIX}:l:{i}")
            for i, city in enumerate(options)
        ]
        rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]

        rows.append([(
            ("🔒 Ciudad obligatoria: sí" if state["strict"]
             else "🔓 Ciudad obligatoria: no"),
            f"{PREFIX}:st",
        )])

        rows.append([
            ("✏ Escribir otra", f"{PREFIX}:lt"),
            ("Sin preferencia", f"{PREFIX}:l:none"),
        ])
        rows.append([nav_back, nav_next])
        rows.append([cancel])

        text = (
            "¿En qué ciudad quieres buscar?\n\n"
            "Con \"ciudad obligatoria\" solo verás ofertas de esa ciudad "
            "(o remotas); si no, las de otras ciudades puntúan menos pero "
            "no se ocultan."
        )

        if state["awaiting_text"]:
            text = "✏ Escríbeme la ciudad (solo el nombre, ej.: Sevilla)."

        return header + text, rows

    goal = " y ".join(
        SEEKING_OPTIONS[k][0].lower()
        for k, (_, value) in SEEKING_OPTIONS.items()
        if value == state["seeking"]
    ) or "sin indicar"

    text = (
        header + "Esto es lo que usaré:\n\n"
        f"• Busco: {goal}\n"
        f"• Áreas: {', '.join(state['areas']) or 'sin indicar'}\n"
        f"• Ciudad: {state['location'] or 'sin preferencia'}"
        f"{' (obligatoria)' if state['strict'] and state['location'] else ''}"
        "\n\n"
        "¿Lo guardo?"
    )

    return text, [
        [("💾 Guardar", f"{PREFIX}:ok")],
        [nav_back, cancel],
    ]


def handle(state: dict, data: str, catalog: dict) -> tuple[dict, str]:
    """Aplica una pulsación. Devuelve (estado nuevo, acción).

    Acción: "show" (volver a pintar), "save" o "cancel".
    """

    state = dict(state, areas=list(state["areas"]), awaiting_text=False)
    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    arg = parts[2] if len(parts) > 2 else ""

    if action == "x":
        return state, "cancel"

    if action == "ok" and state["step"] == "confirm":
        return state, "save"

    if action == "n":
        position = STEPS.index(state["step"])
        state["step"] = STEPS[min(position + 1, len(STEPS) - 1)]

    elif action == "b":
        position = STEPS.index(state["step"])
        state["step"] = STEPS[max(position - 1, 0)]

    elif action == "s" and arg in SEEKING_OPTIONS:
        state["seeking"] = list(SEEKING_OPTIONS[arg][1])
        state["step"] = "areas"

    elif action == "a" and arg.isdigit():
        names = area_names(catalog)

        if int(arg) < len(names):
            name = names[int(arg)]

            if name in state["areas"]:
                state["areas"].remove(name)
            else:
                state["areas"].append(name)

    elif action == "l":
        options = list(LOCATION_OPTIONS)

        if state["location"] and state["location"] not in options:
            options.insert(0, state["location"])

        if arg == "none":
            state["location"] = ""
            state["step"] = "confirm"

        elif arg.isdigit() and int(arg) < len(options):
            state["location"] = options[int(arg)]
            state["step"] = "confirm"

    elif action == "st":
        state["strict"] = not state["strict"]

    
    elif action == "lt":
        state["awaiting_text"] = True

    return state, "show"


def set_location_text(state: dict, text: str) -> dict | None:
    """Aplica una ciudad escrita. None si no es válida."""

    city = sanitize_location(text)

    if city is None:
        return None

    return dict(state, location=city, step="confirm", awaiting_text=False)


def apply_to_profile(
    profile: ProfessionalProfile, state: dict
) -> ProfessionalProfile:
    """Vuelca las respuestas confirmadas sobre el perfil."""

    profile.seeking = list(state["seeking"])
    profile.seeks_internship = "internship" in profile.seeking
    profile.focus_areas = list(state["areas"])
    profile.areas = list(state["areas"]) + [
        a for a in profile.areas if a not in state["areas"]
    ]
    profile.location_hint = state["location"]
    profile.strict_location = bool(state["strict"] and state["location"])

    for key, value in (
        ("seeking", profile.seeking),
        ("focus_areas", profile.focus_areas),
        ("location_hint", profile.location_hint),
    ):
        profile.provenance[key] = "confirmed" if value else "unknown"

    profile.missing = [
        m for m in profile.missing
        if m not in ("opportunity_type", "location", "areas")
        or (m == "areas" and not profile.areas)
    ]

    return profile