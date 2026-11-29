# Windows 文字识别：调用系统自带的 Windows.Media.Ocr（Windows 10/11，无需安装）。
# 必须用 Windows PowerShell 5.1（powershell.exe）运行：PowerShell 7 不支持 WinRT 类型投影。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File windows_ocr.ps1 <图片路径>
# 输出 JSON：{"lang": "...", "lines": [{text, x, y, w, h}]}，坐标为 0–1，原点在左上角。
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
  $W = [double]$decoder.PixelWidth; $H = [double]$decoder.PixelHeight

  # 优先简体中文，其次繁体中文，最后用系统语言
  $engine = $null; $langTag = ''
  foreach ($tag in @('zh-Hans-CN', 'zh-CN', 'zh-Hant-TW', 'zh-TW')) {
    $lang = New-Object Windows.Globalization.Language($tag)
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang); $langTag = $tag; break }
  }
  if ($null -eq $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); if ($engine) { $langTag = $engine.RecognizerLanguage.LanguageTag } }
  if ($null -eq $engine) { @{ error = '这台电脑没有可用的文字识别语言。请在“设置 → 时间和语言 → 语言”中添加中文。' } | ConvertTo-Json -Compress; exit 0 }

  $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $lines = @()
  foreach ($line in $result.Lines) {
    $xs = @(); $ys = @(); $x2 = @(); $y2 = @()
    foreach ($w in $line.Words) { $r = $w.BoundingRect; $xs += $r.X; $ys += $r.Y; $x2 += $r.X + $r.Width; $y2 += $r.Y + $r.Height }
    $minX = ($xs | Measure-Object -Minimum).Minimum; $minY = ($ys | Measure-Object -Minimum).Minimum
    $maxX = ($x2 | Measure-Object -Maximum).Maximum; $maxY = ($y2 | Measure-Object -Maximum).Maximum
    $lines += @{ text = $line.Text; x = $minX / $W; y = $minY / $H; w = ($maxX - $minX) / $W; h = ($maxY - $minY) / $H }
  }
  @{ lang = $langTag; lines = $lines } | ConvertTo-Json -Depth 4 -Compress
} catch {
  @{ error = "识别失败：$($_.Exception.Message)" } | ConvertTo-Json -Compress
}
