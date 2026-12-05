# Topmost pre-screenshot notice for headed windows-mcp Screenshot calls.
# Keep this file ASCII: Windows PowerShell 5.1 reads a BOM-less .ps1 as ANSI.
# Exit codes: 0 = proceed with screenshot, 1 = user canceled.

param(
    [Parameter(Mandatory = $true)]
    [string]$target,
    [int]$timeout_sec = 15,
    [switch]$dry_run
)

if ([string]::IsNullOrWhiteSpace($target) -or $timeout_sec -le 0) {
    Write-Error "Invalid arguments: -target must be non-empty and -timeout_sec must be positive."
    exit 1
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System.Runtime.InteropServices;
public class NoticeDpi {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[NoticeDpi]::SetProcessDPIAware() | Out-Null

function Decode-Zh([string]$escaped) {
    return [regex]::Unescape($escaped)
}

$title_text = Decode-Zh 'AI \u6709\u5934\u622a\u56fe\u63d0\u9192'
$body_text  = (Decode-Zh '\u5373\u5c06\u6709\u5934\u622a\u56fe\uff1a') + $target + "`r`n`r`n" +
              (Decode-Zh '\u8bf7\u786e\u8ba4\u76ee\u6807\u753b\u9762\u53ef\u89c1\u5e76\u6682\u65f6\u677e\u624b\uff0c\u5012\u8ba1\u65f6\u7ed3\u675f\u540e\u5c06\u81ea\u52a8\u5173\u95ed\u6b64\u7a97\u5e76\u622a\u5c4f\u3002')
$ok_prefix  = Decode-Zh '\u7acb\u5373\u622a\u56fe'
$cancel_txt = Decode-Zh '\u53d6\u6d88'

[System.Windows.Forms.Application]::EnableVisualStyles()

$form = New-Object System.Windows.Forms.Form
$form.Text = $title_text
$form.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::FixedDialog
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.ShowInTaskbar = $false
$form.TopMost = $true
$form.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
$form.AutoScaleMode = [System.Windows.Forms.AutoScaleMode]::Font
$form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
$form.ClientSize = New-Object System.Drawing.Size(520, 190)

$label = New-Object System.Windows.Forms.Label
$label.Text = $body_text
$label.Location = New-Object System.Drawing.Point(22, 20)
$label.Size = New-Object System.Drawing.Size(476, 100)
$form.Controls.Add($label)

$script:remaining = $timeout_sec
$script:proceed = $false

$btn_ok = New-Object System.Windows.Forms.Button
$btn_ok.Text = "$ok_prefix ($($script:remaining)s)"
$btn_ok.Location = New-Object System.Drawing.Point(230, 134)
$btn_ok.Size = New-Object System.Drawing.Size(150, 38)
$btn_ok.Add_Click({
    $script:proceed = $true
    $form.Close()
})
$form.Controls.Add($btn_ok)

$btn_cancel = New-Object System.Windows.Forms.Button
$btn_cancel.Text = $cancel_txt
$btn_cancel.Location = New-Object System.Drawing.Point(392, 134)
$btn_cancel.Size = New-Object System.Drawing.Size(106, 38)
$btn_cancel.Add_Click({
    $script:proceed = $false
    $form.Close()
})
$form.Controls.Add($btn_cancel)

$form.AcceptButton = $btn_ok
$form.CancelButton = $btn_cancel

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 1000
$timer.Add_Tick({
    $script:remaining -= 1
    if ($script:remaining -le 0) {
        $timer.Stop()
        $script:proceed = $true
        $form.Close()
    } else {
        $btn_ok.Text = "$ok_prefix ($($script:remaining)s)"
    }
})

if ($dry_run) {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    Write-Output "DRY_RUN_OK title=$title_text ok=$($btn_ok.Text) cancel=$cancel_txt target=$target"
    $timer.Dispose()
    $form.Dispose()
    exit 0
}

$timer.Start()
[void]$form.ShowDialog()
$timer.Stop()
$timer.Dispose()
$form.Dispose()

if ($script:proceed) {
    # Wait one compositor beat so the notice dialog is gone before Screenshot runs.
    Start-Sleep -Milliseconds 200
    exit 0
}
exit 1
