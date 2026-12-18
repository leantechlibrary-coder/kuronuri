"""WordをPDFにするテスト（LibreOfficeがあるときだけ）。"""

import shutil
import zipfile

import pytest

from kuronuri.core import word

pytestmark = pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOfficeがない")


def _docx(path, text):
    """最小限の .docx を作る（架空の文）。"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
    return path


def test_docx_becomes_pdf(tmp_path):
    import pymupdf

    src = _docx(tmp_path / "契約書.docx", "建物賃貸借契約書")
    pdf = word.to_pdf(src, tmp_path / "out")
    doc = pymupdf.open(str(pdf))
    assert "賃貸借" in doc[0].get_text()
    doc.close()
    assert src.exists()


def test_is_word():
    assert word.is_word("a.DOCX") and not word.is_word("a.pdf")
