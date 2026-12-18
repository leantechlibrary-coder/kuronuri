"""架空の見本PDFを samples/ に作る（文字のPDFとスキャン風のPDF）。本物の事件の書類は使わない。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from conftest import LOAN_LINES, make_pdf  # noqa: E402


def main() -> None:
    out = ROOT / "samples"
    out.mkdir(exist_ok=True)
    make_pdf(out / "見本_借用書_文字.pdf", [LOAN_LINES], scanned=False)
    make_pdf(out / "見本_借用書_スキャン.pdf", [LOAN_LINES], scanned=True)
    print(f"作りました: {out}")


if __name__ == "__main__":
    main()
