"""kuronuri を起動する。"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    from .core import offline

    offline.enforce()  # 外への接続を止める（PCの中だけで動く）
    from PyQt6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    if len(sys.argv) > 1:
        win.load(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
