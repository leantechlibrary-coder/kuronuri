"""ビルドの確かめ（kuronuri.exe --selftest）のテスト。"""

import json

import pytest
from conftest import LOAN_LINES, make_pdf
from test_core import FakeOcr

from kuronuri import selftest


def test_selftest_scan_with_ocr_passes(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    report = selftest.run(src, tmp_path / "out.pdf", ocr_engine=FakeOcr(LOAN_LINES),
                          expect=selftest.SAMPLES["loan-scan"])
    assert report["ok"], report["problems"]
    page = report["pages"][0]
    assert page["source"] == "ocr"
    assert page["keeps"] > 0 and page["blacks"] > 0
    assert "氏名" in page["black_kinds"]
    assert (tmp_path / "out.pdf").exists()


def test_selftest_text_sample_passes(tmp_path):
    src = make_pdf(tmp_path / "text.pdf", [LOAN_LINES])
    report = selftest.run(src, tmp_path / "out.pdf", expect=selftest.SAMPLES["loan-text"])
    assert report["ok"], report["problems"]


def test_selftest_fails_when_ocr_misreads_names(tmp_path):
    # OCRが名前を読み違えると（黒くならないので）見本の確かめで落ちる
    bad = [(x, y, t.replace("山田太郎", "山田大部").replace("佐藤花子", "佐藤化子"), s) for x, y, t, s in LOAN_LINES]
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    report = selftest.run(src, tmp_path / "out.pdf", ocr_engine=FakeOcr(bad), expect=selftest.SAMPLES["loan-scan"])
    assert not report["ok"]
    assert any("山田太郎" in p for p in report["problems"])


def test_selftest_expect_source_mismatch_fails(tmp_path):
    src = make_pdf(tmp_path / "text.pdf", [LOAN_LINES])
    report = selftest.run(src, tmp_path / "out.pdf", expect=selftest.SAMPLES["loan-scan"])
    assert not report["ok"]
    assert any("読み方" in p for p in report["problems"])


def test_selftest_scan_without_ocr_fails(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    report = selftest.run(src, tmp_path / "out.pdf", ocr_engine=None)
    assert not report["ok"]
    assert any("OCR" in p for p in report["problems"])


def test_selftest_main_requires_models(tmp_path):
    src = make_pdf(tmp_path / "scan.pdf", [LOAN_LINES], scanned=True)
    rep = tmp_path / "report.json"
    code = selftest.main([str(src), str(tmp_path / "out.pdf"), str(rep)], models_dir=tmp_path / "no_models", gui=False)
    assert code != 0
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert not data["ok"]
    assert any("モデル" in p for p in data["problems"])


def test_selftest_main_records_exception(tmp_path, monkeypatch):
    import kuronuri.core.ocr_engine as oe

    monkeypatch.setattr(oe, "check_models", lambda d: None)
    monkeypatch.setattr(selftest, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("こわれた")))
    rep = tmp_path / "report.json"
    code = selftest.main([str(tmp_path / "a.pdf"), str(tmp_path / "o.pdf"), str(rep)], gui=False)
    assert code == 1
    data = json.loads(rep.read_text(encoding="utf-8"))
    assert not data["ok"] and "こわれた" in data["problems"][0] and "traceback" in data


def test_selftest_main_unknown_sample_fails(tmp_path):
    rep = tmp_path / "report.json"
    code = selftest.main([str(tmp_path / "a.pdf"), str(tmp_path / "o.pdf"), str(rep), "nanika"], gui=False)
    assert code == 1
    assert "見本の種類" in json.loads(rep.read_text(encoding="utf-8"))["problems"][0]


def test_selftest_main_needs_three_arguments(tmp_path):
    with pytest.raises(SystemExit):
        selftest.main([str(tmp_path / "a.pdf")])


def test_selftest_main_writes_fallback_when_report_dir_missing(tmp_path):
    rep = tmp_path / "nai" / "report.json"
    code = selftest.main([str(tmp_path / "a.pdf"), str(tmp_path / "o.pdf"), str(rep)],
                         models_dir=tmp_path / "no_models", gui=False)
    assert code == 2  # 結果をどこにも書けない


def test_selftest_gui_check_runs():
    pytest.importorskip("PyQt6.QtWidgets", exc_type=ImportError)  # Qt の部品（libEGL など）がない所では飛ばす
    selftest.check_gui()
