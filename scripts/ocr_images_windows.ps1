param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePathList,

    [string]$Language = "zh-Hans-CN",

    [switch]$IncludeLayout
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.IRandomAccessStream, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null

function Await-WinRtOperation($Operation, [Type]$ResultType) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object {
            $_.Name -eq "AsTask" -and
            $_.IsGenericMethodDefinition -and
            $_.GetParameters().Count -eq 1 -and
            $_.ToString().StartsWith("System.Threading.Tasks.Task``1")
        } |
        Select-Object -First 1
    if ($null -eq $method) {
        throw "Cannot find WindowsRuntimeSystemExtensions.AsTask"
    }
    $task = $method.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.Wait()
    return $task.Result
}

$ocrLanguage = [Windows.Globalization.Language]::new($Language)
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($ocrLanguage)
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    throw "Windows OCR engine is unavailable for $Language"
}

$pageTexts = New-Object System.Collections.Generic.List[string]
$pageLayouts = New-Object System.Collections.Generic.List[object]
$ImagePaths = $ImagePathList -split '\|'
foreach ($path in $ImagePaths) {
    if (-not (Test-Path -LiteralPath $path)) {
        continue
    }

    $file = Await-WinRtOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Await-WinRtOperation ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    try {
        $decoder = Await-WinRtOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRtOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Await-WinRtOperation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        if ($result.Text.Trim()) {
            $pageTexts.Add($result.Text.Trim())
        }
        if ($IncludeLayout) {
            $lines = @($result.Lines | ForEach-Object {
                $rect = $_.BoundingRect
                [PSCustomObject]@{
                    text = $_.Text
                    x = [double]$rect.X
                    y = [double]$rect.Y
                    width = [double]$rect.Width
                    height = [double]$rect.Height
                }
            })
            $pageLayouts.Add([PSCustomObject]@{
                text = $result.Text.Trim()
                lines = $lines
            })
        }
    }
    finally {
        $stream.Dispose()
    }
}

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
if ($IncludeLayout) {
    Write-Output (@{ pages = @($pageLayouts) } | ConvertTo-Json -Depth 5 -Compress)
}
else {
    Write-Output ($pageTexts -join "`n")
}
