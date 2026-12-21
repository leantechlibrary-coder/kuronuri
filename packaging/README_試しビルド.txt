kuronuri 試しビルド（Windows 64bit）

■ 使い方
1. このフォルダごと、好きな場所（OneDriveの外がおすすめ）に置く。
2. kuronuri.exe を開く。署名していないので、Windowsの「PCを保護しました」が出たら
   「詳細情報」→「実行」で開けます。
3. 「開く…」でPDFかWordのファイルを選ぶ。

■ フォルダの中身
- kuronuri.exe と _internal … アプリ本体（消さない）
- models\onnx … スキャンを読むためのOCRのモデル（PP-OCRv6、Apache-2.0）。消すとスキャンは手で囲むだけになります。
- LICENSE.txt … AGPL-3.0。ソースは https://github.com/leantechlibrary-coder/kuronuri

■ ネット
外には何も送りません（起動の最初に外への接続を止めています）。
