import io
import zipfile

import pytest

from engibot.cv import CVError, MAX_CV_BYTES, extract_text

LONG_TEXT = "Ingeniería de Computadores. Experiencia con C y FreeRTOS."


def make_docx(paragraphs, doctype=False) -> bytes:
    body = "".join(
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
        for text in paragraphs
    )
    prefix = "<!DOCTYPE x>" if doctype else ""
    xml = (
        f'{prefix}<w:document xmlns:w="http://schemas.openxmlformats.org/'
        f'wordprocessingml/2006/main"><w:body>{body}'
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Celda</w:t></w:r></w:p>"
        "</w:tc></w:tr></w:tbl></w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return out


def test_docx_text_and_tables():
    text = extract_text(make_docx([LONG_TEXT, "Segunda línea"]))
    assert "FreeRTOS" in text
    assert "Segunda línea" in text
    assert "Celda" in text


def test_pdf_text():
    text = extract_text(
        make_pdf("Embedded systems engineer with C and VHDL experience")
    )
    assert "VHDL" in text


def test_unsupported_format():
    with pytest.raises(CVError, match="Formato no soportado"):
        extract_text(b"hola, esto no es un cv" * 10)


def test_legacy_doc_rejected():
    with pytest.raises(CVError, match=".doc antiguo"):
        extract_text(b"\xd0\xcf\x11\xe0" + b"0" * 100)


def test_too_large():
    with pytest.raises(CVError, match="5 MB"):
        extract_text(b"%PDF-" + b"0" * MAX_CV_BYTES)


def test_zip_without_document_xml():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("otro.txt", "x")
    with pytest.raises(CVError, match="Word válido"):
        extract_text(buffer.getvalue())


def test_docx_with_doctype_rejected():
    with pytest.raises(CVError, match="XML no permitido"):
        extract_text(make_docx([LONG_TEXT], doctype=True))


def test_empty_text_message():
    with pytest.raises(CVError, match="escaneado"):
        extract_text(make_docx(["Hola"]))


def test_corrupt_pdf():
    with pytest.raises(CVError, match="leer el PDF"):
        extract_text(b"%PDF-1.4 esto esta corrupto")