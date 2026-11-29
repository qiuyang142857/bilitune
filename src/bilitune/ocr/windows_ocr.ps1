# Windows OCR using the built-in Windows.Media.Ocr API (Windows 10/11, nothing to install).
# KEEP THIS FILE ASCII-ONLY: Windows PowerShell 5.1 reads BOM-less scripts in the legacy
# code page, so any Chinese text here would corrupt the script and cause parser errors.
# Must run under Windows PowerShell 5.1 (powershell.exe); PowerShell 7 has no WinRT projection.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File windows_ocr.ps1 <image>
# Output (one JSON line): {"lang": "...", "lines": [{text, x, y, w, h}]}  coords 0-1, origin top-left
#                     or: {"error_code": "...", "detail": "..."}
param([Parameter(Mandatory = $true)][string]$Path)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
  $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
  $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
  $null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
      $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
  function Await($op, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
    $null = $task.Wait(-1)
    $task.Result
  }
  $full = (Resolve-Path -LiteralPath $Path).Path
  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($full)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  # NOTE: PowerShell variable names are case-insensitive, so never reuse these names in loops.
  $imgW = [double]$decoder.PixelWidth; $imgH = [double]$decoder.PixelHeight

  # Prefer Simplified Chinese, then Traditional Chinese, then the user's languages.
  $engine = $null; $langTag = ''
  foreach ($tag in @('zh-Hans-CN', 'zh-CN', 'zh-Hant-TW', 'zh-TW')) {
    $lang = New-Object Windows.Globalization.Language($tag)
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) {
      $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang); $langTag = $tag; break
    }
  }
  if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if ($engine) { $langTag = $engine.RecognizerLanguage.LanguageTag }
  }
  if ($null -eq $engine) { @{ error_code = 'no_language' } | ConvertTo-Json -Compress; exit 0 }

  $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $lines = @()
  foreach ($line in $result.Lines) {
    $xs = @(); $ys = @(); $x2 = @(); $y2 = @()
    foreach ($word in $line.Words) {
      $r = $word.BoundingRect
      $xs += $r.X; $ys += $r.Y; $x2 += $r.X + $r.Width; $y2 += $r.Y + $r.Height
    }
    $minX = ($xs | Measure-Object -Minimum).Minimum; $minY = ($ys | Measure-Object -Minimum).Minimum
    $maxX = ($x2 | Measure-Object -Maximum).Maximum; $maxY = ($y2 | Measure-Object -Maximum).Maximum
    $lines += @{ text = $line.Text; x = $minX / $imgW; y = $minY / $imgH; w = ($maxX - $minX) / $imgW; h = ($maxY - $minY) / $imgH }
  }
  @{ lang = $langTag; lines = $lines } | ConvertTo-Json -Depth 4 -Compress
} catch {
  @{ error_code = 'failed'; detail = "$($_.Exception.Message)" } | ConvertTo-Json -Compress
}
