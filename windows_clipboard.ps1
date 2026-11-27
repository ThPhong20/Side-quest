$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$inputStream = [Console]::OpenStandardInput()
$outputStream = [Console]::OpenStandardOutput()
$mode = $inputStream.ReadByte()

if ($mode -eq 82) {
    $clipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
    if ($null -eq $clipboard) { exit 0 }

    # Snipping tools and browsers can expose a PNG alongside the bitmap.
    $png = $clipboard.GetData('PNG', $false)
    if ($png -is [System.IO.MemoryStream]) {
        $outputStream.WriteByte(80)
        $png.WriteTo($outputStream)
    } else {
        $image = $clipboard.GetData([System.Windows.Forms.DataFormats]::Bitmap)
        if ($image -is [System.Drawing.Image]) {
            $encoded = New-Object System.IO.MemoryStream
            try {
                $image.Save($encoded, [System.Drawing.Imaging.ImageFormat]::Png)
                $outputStream.WriteByte(80)
                $encoded.WriteTo($outputStream)
            } finally {
                $encoded.Dispose()
                $image.Dispose()
            }
        } elseif ($clipboard.GetDataPresent([System.Windows.Forms.DataFormats]::UnicodeText)) {
            $text = $clipboard.GetData([System.Windows.Forms.DataFormats]::UnicodeText)
            $bytes = [System.Text.Encoding]::UTF8.GetBytes([string]$text)
            $outputStream.WriteByte(84)
            $outputStream.Write($bytes, 0, $bytes.Length)
        }
    }
    $outputStream.Flush()
    exit 0
}

$payload = New-Object System.IO.MemoryStream
try {
    $inputStream.CopyTo($payload)
    $payload.Position = 0
    $data = New-Object System.Windows.Forms.DataObject
    if ($mode -eq 84) {
        $text = [System.Text.Encoding]::UTF8.GetString($payload.ToArray())
        $data.SetData([System.Windows.Forms.DataFormats]::UnicodeText, $text)
        [System.Windows.Forms.Clipboard]::SetDataObject($data, $true, 10, 100)
    } elseif ($mode -eq 80) {
        $image = [System.Drawing.Image]::FromStream($payload)
        try {
            $payload.Position = 0
            $data.SetData('PNG', $false, $payload)
            $data.SetImage($image)
            [System.Windows.Forms.Clipboard]::SetDataObject($data, $true, 10, 100)
        } finally {
            $image.Dispose()
        }
    } else {
        throw 'Unknown clipboard operation.'
    }
} finally {
    $payload.Dispose()
}
