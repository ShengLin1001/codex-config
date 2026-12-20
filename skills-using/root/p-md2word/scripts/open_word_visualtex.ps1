<#
.SYNOPSIS
    Launch VisualTeX and open a Word (.docx) document to convert OMML equations into MathType 7 OLE.
.DESCRIPTION
    Creates an OMML backup copy first (preserving original Heading 3 bold formatting for post-conversion
    diff/repair via check_word_rl.py -omml_backup ... -fix_visualtex_bold), starts VisualTeX if not
    running, and optionally invokes VisualTeX.WordVsto.Object.OnConvertOmmlToMathTypeDocument($null).
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$DocxPath,

    [string]$BackupPath = "",

    [string]$VisualTeXExe = "D:\software\office\VisualTeX\visualtex.exe",

    [switch]$Convert,

    [switch]$SkipBackup
)

$ErrorActionPreference = "Stop"

$resolvedDocx = (Resolve-Path -LiteralPath $DocxPath).Path
if (-not (Test-Path -LiteralPath $resolvedDocx)) {
    Write-Error "DOCX not found: $DocxPath"
    exit 1
}

if (-not $SkipBackup) {
    if ([string]::IsNullOrWhiteSpace($BackupPath)) {
        $dir = Split-Path -Parent $resolvedDocx
        $stem = [System.IO.Path]::GetFileNameWithoutExtension($resolvedDocx)
        $BackupPath = Join-Path $dir ($stem + "_omml_backup.docx")
    }
    Copy-Item -LiteralPath $resolvedDocx -Destination $BackupPath -Force
    Write-Output "OMML backup saved: $BackupPath"
}

if (Test-Path -LiteralPath $VisualTeXExe) {
    $vtRunning = Get-Process -Name "visualtex" -ErrorAction SilentlyContinue
    if (-not $vtRunning) {
        Start-Process -FilePath $VisualTeXExe
        Start-Sleep -Seconds 2
        Write-Output "Started VisualTeX: $VisualTeXExe"
    }
} else {
    Write-Warning "VisualTeX executable not found at $VisualTeXExe; continuing with Word COM."
}

$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $true
    $doc = $word.Documents.Open($resolvedDocx)

    if ($Convert) {
        $addin = $word.COMAddIns | Where-Object { $_.ProgId -like "*VisualTeX*" } | Select-Object -First 1
        if ($null -eq $addin -or $null -eq $addin.Object) {
            throw "VisualTeX COM add-in is not loaded in Word. Open Word manually and verify VisualTeX add-in is enabled."
        }
        Write-Output "Invoking VisualTeX OnConvertOmmlToMathTypeDocument..."
        $addin.Object.OnConvertOmmlToMathTypeDocument($null)
        $doc.Save()
        $doc.Close()
        $doc = $null
        $word.Quit()
        $word = $null
        Write-Output "VisualTeX conversion completed and saved: $resolvedDocx"
    } else {
        Write-Output "Opened in Word for manual VisualTeX conversion: $resolvedDocx"
    }
} finally {
    if ($Convert -and $null -ne $doc) {
        try { $doc.Close($false) } catch {}
    }
    if ($Convert -and $null -ne $word) {
        try { $word.Quit() } catch {}
    }
}
