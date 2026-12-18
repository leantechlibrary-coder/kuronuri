# kuronuri：Word に、Word の文書を PDF で保存させる（Windows だけ）。パスは引数で受け取り、文字列から命令を組み立てない。
param(
    [Parameter(Mandatory = $true)][string]$InputPath,
    [Parameter(Mandatory = $true)][string]$OutputPath
)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    # マクロは動かさない（3 = msoAutomationSecurityForceDisable）
    $word.AutomationSecurity = 3
    # 読み取り専用で開き、最近使ったファイルにも載せない（元のファイルは書き換えない）
    $doc = $word.Documents.Open($InputPath, $false, $true, $false)
    try {
        $doc.ExportAsFixedFormat($OutputPath, 17)  # 17 = PDF
    } finally {
        $doc.Close([ref]0)
    }
} finally {
    $word.Quit()
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($word)
}
