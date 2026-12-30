# 用 Windows 內建 OCR（zh-Hant-TW）辨識圖片，輸出每個字詞的位置。
#   powershell -ExecutionPolicy Bypass -File tools/official/ocr.ps1 -Out result.json -Scale 2 a.png b.png ...
#   powershell -ExecutionPolicy Bypass -File tools/official/ocr.ps1 -Out result.json -Scale 1 -List paths.txt
# 輸出：JSON 陣列，每張圖一筆 { path, width, height, words: [[text, x, y, w, h], ...] }（座標已換回原圖尺寸）
[CmdletBinding(PositionalBinding = $false)]
param(
  [Parameter(Mandatory = $true)][string]$Out,
  [double]$Scale = 2.0,
  [string]$List,
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$Paths
)
# 圖片很多時用清單檔（一行一個路徑），避免命令列太長
if ($List) { $Paths = @(Get-Content -LiteralPath $List -Encoding UTF8 | Where-Object { $_.Trim() }) }
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$type) {
  $task = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
  $task.Wait(-1) | Out-Null
  $task.Result
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('zh-Hant-TW'))
$results = New-Object System.Collections.Generic.List[object]
foreach ($p in $Paths) {
  $full = (Resolve-Path $p).Path
  # 放大後辨識，小字比較準；倍數 1 就直接用原檔
  $src = [System.Drawing.Image]::FromFile($full)
  $srcW = $src.Width; $srcH = $src.Height
  $tmp = $null
  if ($Scale -ne 1) {
    $w = [int]($srcW * $Scale); $h = [int]($srcH * $Scale)
    $bmp = New-Object System.Drawing.Bitmap $w, $h
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.DrawImage($src, 0, 0, $w, $h)
    $tmp = [System.IO.Path]::GetTempFileName() + ".png"
    $bmp.Save($tmp, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
  }
  $src.Dispose()
  $target = if ($tmp) { $tmp } else { $full }

  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($target)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $ocr = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $words = New-Object System.Collections.Generic.List[object]
  foreach ($line in $ocr.Lines) {
    foreach ($wd in $line.Words) {
      $r = $wd.BoundingRect
      $words.Add(@($wd.Text, [math]::Round($r.X / $Scale, 1), [math]::Round($r.Y / $Scale, 1),
                   [math]::Round($r.Width / $Scale, 1), [math]::Round($r.Height / $Scale, 1)))
    }
  }
  $stream.Dispose(); $bitmap.Dispose()
  if ($tmp) { Remove-Item $tmp -ErrorAction SilentlyContinue }
  $results.Add([ordered]@{ path = $full; width = $srcW; height = $srcH; words = $words })
}
$json = ConvertTo-Json -InputObject $results -Depth 6 -Compress
[System.IO.File]::WriteAllText($Out, $json, (New-Object System.Text.UTF8Encoding $false))
