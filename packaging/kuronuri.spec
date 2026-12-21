# PyInstaller の設定（--onedir、窓のアプリ）。
# 使い方: 先に `pip install --no-deps .` で kuronuri を入れてから（下の collect_* が入った kuronuri を見るため）、
#   pyinstaller packaging/kuronuri.spec --noconfirm
# OCRのモデルはここでは入れない。ビルドのあとで dist/kuronuri/models/onnx に置く（.github/workflows/build.yml）。
import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = []
datas += collect_data_files("kuronuri")          # 書類の項目一覧（data/doc_types.json）、Word変換の word_to_pdf.ps1
datas += collect_data_files("sudachipy")         # 形態素解析の設定・文字の定義
datas += collect_data_files("sudachidict_core")  # 形態素解析の辞書（氏名を見つけるのに要る）

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[os.path.join(SPECPATH, "..", "src")],
    datas=datas,
    hiddenimports=collect_submodules("kuronuri") + ["sudachidict_core"],
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="kuronuri",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="kuronuri", upx=False)
