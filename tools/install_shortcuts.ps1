# Adds the Command Center shortcuts for this user. Safe to re-run (it replaces them).
#   Start menu + desktop: "Command Center" opens the dashboard (starts the server first if needed).
#   Startup folder: "Command Center server" starts the server at sign-in with no window and no browser.
# Remove: delete those three .lnk files. Run: powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
$root = Split-Path -Parent $PSScriptRoot
$pyw  = "C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\pythonw.exe"
$icon = Join-Path $root "web\favicon.ico"
$shell = New-Object -ComObject WScript.Shell

function Add-Shortcut($path, $arguments, $description) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $pyw
    $s.Arguments = $arguments
    $s.WorkingDirectory = $root
    $s.IconLocation = "$icon,0"
    $s.Description = $description
    $s.Save()
    "Added $path"
}

$launch = '"' + (Join-Path $root "launch.pyw") + '"'
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "Command Center.lnk") $launch "Open Command Center"
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Desktop")) "Command Center.lnk") $launch "Open Command Center"
Add-Shortcut (Join-Path ([Environment]::GetFolderPath("Startup")) "Command Center server.lnk") "$launch --no-browser" "Start the Command Center server at sign-in"
