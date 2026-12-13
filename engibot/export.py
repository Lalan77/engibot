"""Exportación de las ofertas con feedback a CSV."""

import csv
import io

COLUMNS = [
    ("title", "Puesto"),
    ("company", "Empresa"),
    ("location", "Ubicación"),
    ("job_type", "Tipo"),
    ("work_mode", "Modalidad"),
    ("source", "Fuente"),
    ("score", "Nota"),
    ("state", "Estado"),
    ("reason", "Motivo del descarte"),
    ("feedback_at", "Fecha del feedback"),
    ("sent_at", "Notificada"),
    ("published_at", "Publicada"),
    ("url", "Enlace"),
]

# Una celda que empieza así podría ejecutarse como fórmula al abrir el
# CSV en Excel o LibreOffice ("CSV injection").
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value) -> str:
    """Convierte un valor en texto seguro para una celda de CSV."""

    text = "" if value is None else str(value)

    if text.startswith(FORMULA_STARTS):
        return "'" + text

    return text


def rows_to_csv(rows: list[dict]) -> bytes:
    """Genera el CSV (UTF-8 con BOM y ';' para que Excel en español lo abra)."""

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow([label for _, label in COLUMNS])

    for row in rows:
        writer.writerow([safe_cell(row.get(key)) for key, _ in COLUMNS])

    return buffer.getvalue().encode("utf-8-sig")