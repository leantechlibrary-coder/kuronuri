"""ビルドの確かめ（kuronuri.exe --selftest）のテスト。"""

import json

import pytest
from conftest import LOAN_LINES, make_pdf
from test_core import FakeOcr

from kuronuri import selftest


def test_selftest_scan_with_ocr_passes(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    report = selftest.run(src, tmp_path / "out.pdf", ocr_engine=FakeOcr(LOAN_LINES))
    assert report["ok"], report["problems"]
    page = report["pages"][0]
    assert page["source"] == "ocr"
    assert page["keeps"] > 0 and page["blacks"] > 0
    assert (tmp_path / "out.pdf").exists()


def test_selftest_scan_without_ocr_fails(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    report = selftest.run(src, tmp_path / "out.pdf", ocr_engine=None)
    assert not report["ok"]
    assert any("OCR" in p for p in report["problems"])


def test_selftest_main_requires_models(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    rep = tmp_path / "report.json"
    code = selftest.main([str(src), str(tmp_path / "out.pdf"), str(rep)], models_dir=tmp_path / "no_models")
    assert code != 0
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert not data["ok"]
    assert any("モデル" in p for p in data["problems"])


def test_selftest_main_needs_three_arguments(tmp_path):
    with pytest.raises(SystemExit):
        selftest.main([str(tmp_path / "a.pdf")])
