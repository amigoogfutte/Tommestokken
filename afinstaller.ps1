# Afinstallation af "Sagsarkiv - Tommestokken"
Add-Type -AssemblyName System.Windows.Forms
$Navn  = "Sagsarkiv - Tommestokken"
$Id    = "NyesteBilleder"
$Mappe = Join-Path $env:LOCALAPPDATA "Programs\$Id"

$svar = [System.Windows.Forms.MessageBox]::Show("Vil du fjerne $Navn fra computeren?`n`nDine billeder bliver ikke rørt.", "Afinstallér $Navn", "YesNo", "Question")
if ($svar -ne "Yes") { exit 0 }

Remove-Item (Join-Path ([Environment]::GetFolderPath("Programs")) "$Navn.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "$Navn.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Programs")) "Nyeste billeder.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "Nyeste billeder.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Id" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:APPDATA $Id) -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $Mappe -Recurse -Force -ErrorAction SilentlyContinue

[System.Windows.Forms.MessageBox]::Show("$Navn er fjernet.", "Afinstallér $Navn", "OK", "Information") | Out-Null
