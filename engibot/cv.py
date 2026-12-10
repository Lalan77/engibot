import io
import logging
import zipfile
from xml.etree import ElementTree

from pypdf import PdfReader


logger = logging.getLogger(__name__)


# ==================================================
# LÍMITES
# ==================================================

MAX_CV_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 20
MAX_DOCX_XML_BYTES = 20 * 1024 * 1024
MIN_TEXT_CHARS = 50

WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


# ==================================================
# EXCEPCIONES
# ==================================================

class CVError(Exception):
    """Error al leer el currículum. El mensaje es apto para el usuario."""

    pass


# ==================================================
# DETECCIÓN DE FORMATO
# ==================================================

def detect_format(data: bytes) -> str:
    """Detecta el formato por el contenido, no por la extensión."""

    if data.startswith(b"%PDF-"):
        return "pdf"

    if data.startswith(b"PK"):
        return "docx"

    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise CVError(
            "El formato .doc antiguo no está soportado. "
            "Guarda el archivo como .docx o PDF."
        )

    raise CVError(
        "Formato no soportado. Envía un PDF o un .docx."
    )


# ==================================================
# PDF
# ==================================================

def extract_pdf_text(data: bytes) -> str:
    """Extrae el texto de un PDF."""

    try:
        reader = PdfReader(io.BytesIO(data))

        if reader.is_encrypted:
            raise CVError("El PDF está protegido con contraseña.")

        pages = reader.pages[:MAX_PDF_PAGES]

        return "\n".join(
            (page.extract_text() or "") for page in pages
        )

    except CVError:
        raise

    except Exception as error:
        logger.warning(
            "Error leyendo PDF: %s", type(error).__name__
        )
        raise CVError("No se ha podido leer el PDF.") from error


# ==================================================
# DOCX
# ==================================================

def extract_docx_text(data: bytes) -> str:
    """Extrae el texto de un .docx (incluidas las tablas)."""

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:

            try:
                info = archive.getinfo("word/document.xml")

            except KeyError as error:
                raise CVError(
                    "El archivo no es un documento Word válido."
                ) from error

            if info.file_size > MAX_DOCX_XML_BYTES:
                raise CVError("El documento es demasiado grande.")

            xml = archive.read(info)

    except CVError:
        raise

    except zipfile.BadZipFile as error:
        raise CVError(
            "El archivo no es un documento Word válido."
        ) from error

    # Evita entidades externas o expansivas en XML no confiable
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise CVError("El documento contiene XML no permitido.")

    try:
        root = ElementTree.fromstring(xml)

    except ElementTree.ParseError as error:
        raise CVError("No se ha podido leer el documento.") from error

    lines = []

    for paragraph in root.iter(f"{WORD_NS}p"):

        parts = []

        for node in paragraph.iter():

            if node.tag == f"{WORD_NS}t" and node.text:
                parts.append(node.text)

            elif node.tag == f"{WORD_NS}tab":
                parts.append(" ")

            elif node.tag == f"{WORD_NS}br":
                parts.append("\n")

        line = "".join(parts).strip()

        if line:
            lines.append(line)

    return "\n".join(lines)


# ==================================================
# ENTRADA PRINCIPAL
# ==================================================

def extract_text(data: bytes) -> str:
    """Extrae el texto de un CV en PDF o DOCX."""

    if len(data) > MAX_CV_BYTES:
        raise CVError("El archivo supera el límite de 5 MB.")

    file_format = detect_format(data)

    if file_format == "pdf":
        text = extract_pdf_text(data)
    else:
        text = extract_docx_text(data)

    text = text.strip()

    if len(text) < MIN_TEXT_CHARS:
        raise CVError(
            "No he encontrado texto en el documento. "
            "Si es un PDF escaneado (una imagen), no puedo leerlo. "
            "Envía una versión con texto seleccionable."
        )

    return text