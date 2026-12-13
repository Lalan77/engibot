"""Adaptación por feedback: aprende qué te gusta de lo que guardas y descartas.

Es un modelo simple y explicable (no una caja negra):
  1. Cada oferta con feedback se describe con "rasgos": áreas y
     tecnologías de su título, empresa y tipo (prácticas, junior...).
  2. Guardar o postular suma a favor de sus rasgos; descartar suma en
     contra, según el motivo que indiques (ubicación, tema, empresa...).
  3. La nota de una oferta nueva se ajusta con lo aprendido de sus rasgos,
     con un tope para que el feedback nunca domine la puntuación.
"""

from dataclasses import dataclass, field

from engibot.models import JobOffer
from engibot.scoring import (
    MAX_SCORE_WITHOUT_TOPIC,
    ScoreResult,
    is_internship,
    matching_terms,
    normalize,
)

# Motivos al descartar (código del botón -> nombre interno).
REASONS = {
    "l": "location",
    "t": "topic",
    "c": "company",
    "n": "level",
    "x": "none",
}

STATE_WEIGHTS = {"saved": 1.0, "applied": 2.0}
DISCARD_WEIGHT = 1.0
UNSPECIFIED_DISCARD_FACTOR = 0.5

# Qué rasgos penaliza cada motivo de descarte.
REASON_KINDS = {
    "topic": ("area", "tech"),
    "company": ("company",),
    "level": ("type",),
    "location": (),
    "none": ("area", "tech", "company", "type"),
}

ADJUSTMENT_PER_FEATURE = 6.0   # puntos máximos por rasgo
ADJUSTMENT_TOTAL_CAP = 15.0    # puntos máximos en total por oferta
PRIOR = 2.0                    # evita fiarse de un solo ejemplo
MIN_EVIDENCE = 2.0             # evidencia mínima para usar un rasgo
MIN_VISIBLE_ADJUSTMENT = 0.5


@dataclass
class Model:
    """Evidencia acumulada por rasgo: [a favor, en contra]."""

    evidence: dict[str, list[float]] = field(default_factory=dict)

    def add(self, feature: str, favor: float = 0.0, against: float = 0.0):
        entry = self.evidence.setdefault(feature, [0.0, 0.0])
        entry[0] += favor
        entry[1] += against

    def __bool__(self) -> bool:
        return bool(self.evidence)


def offer_features(offer: JobOffer, catalog: dict) -> list[str]:
    """Rasgos de una oferta: "area:FPGA", "tech:C", "company:x", "type:..."."""

    features = []

    for area, synonyms in catalog["areas"].items():
        if matching_terms(offer.title, [area, *synonyms]):
            features.append(f"area:{area}")

    area_names = {f.split(":", 1)[1].casefold() for f in features}

    for tech in matching_terms(offer.title, catalog["technologies"]):
        # "FPGA" es a la vez área y tecnología: se cuenta una sola vez.
        if tech.casefold() not in area_names:
            features.append(f"tech:{tech}")

    if offer.company.strip():
        features.append(f"company:{normalize(offer.company.strip())}")

    if is_internship(offer):
        features.append("type:internship")
    elif offer.job_type.value != "unknown":
        features.append(f"type:{offer.job_type.value}")

    return features


def build_model(
    entries: list[tuple[JobOffer, str, str | None]], catalog: dict
) -> Model:
    """Construye el modelo a partir de (oferta, estado, motivo)."""

    model = Model()

    for offer, state, reason in entries:

        features = offer_features(offer, catalog)

        if state in STATE_WEIGHTS:

            for feature in features:
                model.add(feature, favor=STATE_WEIGHTS[state])

        elif state == "discarded":

            reason = reason if reason in REASON_KINDS else "none"
            weight = DISCARD_WEIGHT * (
                UNSPECIFIED_DISCARD_FACTOR if reason == "none" else 1.0
            )

            for feature in features:
                if feature.split(":")[0] in REASON_KINDS[reason]:
                    model.add(feature, against=weight)

    return model


def feature_adjustment(favor: float, against: float) -> float:
    """Puntos de un rasgo según su evidencia (0 si hay poca)."""

    total = favor + against

    if total < MIN_EVIDENCE:
        return 0.0

    return ADJUSTMENT_PER_FEATURE * (favor - against) / (total + PRIOR)


def feature_label(feature: str) -> str:
    kind, _, name = feature.partition(":")
    names = {"area": "área", "tech": "tecnología",
             "company": "empresa", "type": "tipo"}
    return f"{names[kind]} {name}"


def learn_user_model(db, user_id: int, catalog: dict) -> Model:
    """Modelo de un usuario a partir de todo su feedback guardado."""

    return build_model(db.list_feedback(user_id), catalog)


def apply_learning(
    result: ScoreResult, offer: JobOffer, model: Model, catalog: dict
) -> ScoreResult:
    """Ajusta la nota de una oferta con lo aprendido (y lo explica)."""

    if result.excluded or not model:
        return result

    details = []

    for feature in offer_features(offer, catalog):

        favor, against = model.evidence.get(feature, (0.0, 0.0))
        points = feature_adjustment(favor, against)

        if points:
            details.append((points, feature, favor, against))

    total = max(
        -ADJUSTMENT_TOTAL_CAP,
        min(ADJUSTMENT_TOTAL_CAP, sum(d[0] for d in details)),
    )

    if abs(total) < MIN_VISIBLE_ADJUSTMENT:
        return result

    score = max(0.0, min(100.0, result.score + total))

    if result.gated:
        score = min(score, MAX_SCORE_WITHOUT_TOPIC)

    result.score = round(score, 1)

    details.sort(key=lambda d: -abs(d[0]))
    shown = ", ".join(
        f"{feature_label(f)}: {favor:g} a favor / {against:g} en contra"
        for _, f, favor, against in details[:3]
    )
    result.reasons.append(
        f"Aprendido de tu feedback ({total:+.1f}): {shown}"
    )

    return result


def describe_model(model: Model, limit: int = 5) -> str:
    """Resumen legible de lo aprendido (para /aprendizaje)."""

    rated = [
        (feature_adjustment(favor, against), feature, favor, against)
        for feature, (favor, against) in model.evidence.items()
    ]
    rated = [r for r in rated if r[0]]

    if not rated:
        return (
            "Todavía no he aprendido nada: necesito más feedback. "
            "Guarda, descarta o marca candidaturas (y dime el motivo al "
            "descartar)."
        )

    likes = sorted((r for r in rated if r[0] > 0), reverse=True)[:limit]
    dislikes = sorted(r for r in rated if r[0] < 0)[:limit]

    def lines(items):
        return "\n".join(
            f"• {feature_label(f)}: {points:+.1f} "
            f"({favor:g} a favor, {against:g} en contra)"
            for points, f, favor, against in items
        ) or "• (nada todavía)"

    return (
        "🧠 LO QUE HE APRENDIDO DE TU FEEDBACK\n\n"
        f"👍 Te gusta:\n{lines(likes)}\n\n"
        f"👎 Te gusta menos:\n{lines(dislikes)}\n\n"
        f"Ajusta la nota de cada oferta hasta ±{ADJUSTMENT_TOTAL_CAP:g} "
        "puntos. /reset borra lo aprendido."
    )