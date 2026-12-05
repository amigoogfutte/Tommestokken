# Installationsprogram for "Sagsarkiv - Tommestokken"
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

$Navn     = "Sagsarkiv - Tommestokken"
$Id       = "NyesteBilleder"
$Version  = "5.7"
$Kilde    = Split-Path -Parent $MyInvocation.MyCommand.Path
$Mappe    = Join-Path $env:LOCALAPPDATA "Programs\$Id"
$StartMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "$Navn.lnk"
$Skrivebord = Join-Path ([Environment]::GetFolderPath("Desktop")) "$Navn.lnk"

function Besked($tekst, $knapper = "OK", $ikon = "Information") {
    return [System.Windows.Forms.MessageBox]::Show($tekst, "Installér $Navn", $knapper, $ikon)
}

# --- Tjek at zip-filen er pakket ud ---
if (-not (Test-Path (Join-Path $Kilde "nyeste_billeder.py")) -or -not (Test-Path (Join-Path $Kilde "modeller"))) {
    Besked "Pak zip-filen ud først (højreklik > Udpak alle), og kør derefter Installer.bat fra den udpakkede mappe." "OK" "Warning" | Out-Null
    exit 1
}

# --- Find Python ---
function Find-Python {
    $kandidater = @()
    foreach ($kmd in @("py", "python")) {
        $c = Get-Command $kmd -ErrorAction SilentlyContinue
        if ($c) { $kandidater += $c.Source }
    }
    $kandidater += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object FullName
    $kandidater += Get-ChildItem "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object FullName
    foreach ($k in $kandidater) {
        try {
            $arg = @("-c", "import sys, tkinter; print(sys.executable)")
            if ((Split-Path -Leaf $k) -eq "py.exe") { $arg = @("-3") + $arg }
            $exe = & $k @arg 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe.Trim())) { return $exe.Trim() }
        } catch { }
    }
    return $null
}

$Python = Find-Python
if (-not $Python) {
    $svar = Besked "Programmet kræver Python, som ikke er installeret.`n`nVil du installere Python nu? (gratis, tager et par minutter)" "YesNo" "Question"
    if ($svar -ne "Yes") { exit 1 }
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Installerer Python... vent venligst."
        winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
        $Python = Find-Python
    }
    if (-not $Python) {
        Besked "Python kunne ikke installeres automatisk.`n`nHent det fra python.org (siden åbner nu). Husk flueben i 'Add python.exe to PATH'. Kør derefter Installer.bat igen." "OK" "Warning" | Out-Null
        Start-Process "https://www.python.org/downloads/"
        exit 1
    }
}
$PythonW = Join-Path (Split-Path -Parent $Python) "pythonw.exe"
if (-not (Test-Path $PythonW)) { $PythonW = $Python }

# --- Installer pakker til billedvisning ---
Write-Host "Installerer pakker til billedvisning og ansigtsgenkendelse (kan tage et par minutter)..."
$Pakker = @("pillow", "pillow-heif", "numpy", "opencv-python")
& $Python -m pip install --upgrade --disable-pip-version-check @Pakker
if ($LASTEXITCODE -ne 0) {
    & $Python -m pip install --user --upgrade --disable-pip-version-check @Pakker
}
# Tekstlæsning af følgesedler (Windows' indbyggede OCR) og PDF-filer - må gerne fejle uden at stoppe installationen
Write-Host "Installerer tekstlæsning til følgesedler..."
$Ekstra = @("pypdfium2", "pypdf", "winrt-runtime", "winrt-Windows.Foundation", "winrt-Windows.Foundation.Collections",
            "winrt-Windows.Media.Ocr", "winrt-Windows.Globalization", "winrt-Windows.Graphics.Imaging",
            "winrt-Windows.Storage.Streams")
foreach ($p in $Ekstra) {
    & $Python -m pip install --upgrade --disable-pip-version-check $p 2>$null
    if ($LASTEXITCODE -ne 0) { & $Python -m pip install --user --upgrade --disable-pip-version-check $p 2>$null }
}
& $Python -c "import PIL" 2>$null
if ($LASTEXITCODE -ne 0) {
    Besked "Pakken til billedvisning kunne ikke installeres. Tjek at du er på internettet, og prøv igen." "OK" "Error" | Out-Null
    exit 1
}

# --- Kopiér programfiler ---
New-Item -ItemType Directory -Force -Path $Mappe | Out-Null
foreach ($f in @("nyeste_billeder.py", "ikon.ico", "afinstaller.ps1")) {
    Copy-Item (Join-Path $Kilde $f) (Join-Path $Mappe $f) -Force
}
Copy-Item (Join-Path $Kilde "modeller") $Mappe -Recurse -Force
$Script = Join-Path $Mappe "nyeste_billeder.py"
$Ikon   = Join-Path $Mappe "ikon.ico"

# --- Genveje ---
$shell = New-Object -ComObject WScript.Shell
function Lav-Genvej($sti) {
    $g = $shell.CreateShortcut($sti)
    $g.TargetPath = $PythonW
    $g.Arguments = "`"$Script`""
    $g.WorkingDirectory = $Mappe
    $g.IconLocation = "$Ikon,0"
    $g.Description = "Billeder, følgesedler og sager – samlet ét sted"
    $g.Save()
}
Lav-Genvej $StartMenu

# fjern genveje fra før programmet skiftede navn
foreach ($gl in @((Join-Path ([Environment]::GetFolderPath("Programs")) "Nyeste billeder.lnk"),
                  (Join-Path ([Environment]::GetFolderPath("Desktop")) "Nyeste billeder.lnk"))) {
    Remove-Item $gl -Force -ErrorAction SilentlyContinue
}

$svar = Besked "Vil du også have et ikon på skrivebordet?" "YesNo" "Question"
if ($svar -eq "Yes") { Lav-Genvej $Skrivebord }

# --- Registrér i Windows' liste over apps (så det kan afinstalleres) ---
$Reg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Id"
New-Item -Path $Reg -Force | Out-Null
$afinst = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $Mappe 'afinstaller.ps1')`""
Set-ItemProperty $Reg -Name DisplayName     -Value $Navn
Set-ItemProperty $Reg -Name DisplayVersion  -Value $Version
Set-ItemProperty $Reg -Name Publisher       -Value "Jesper Fløjborg"
Set-ItemProperty $Reg -Name DisplayIcon     -Value $Ikon
Set-ItemProperty $Reg -Name InstallLocation -Value $Mappe
Set-ItemProperty $Reg -Name UninstallString -Value $afinst
Set-ItemProperty $Reg -Name NoModify -Value 1 -Type DWord
Set-ItemProperty $Reg -Name NoRepair -Value 1 -Type DWord

# --- Færdig ---
$svar = Besked "$Navn er installeret!`n`nDu finder det i Start-menuen$(if (Test-Path $Skrivebord) {' og på skrivebordet'}).`n`nVil du starte programmet nu?" "YesNo" "Information"
if ($svar -eq "Yes") { Start-Process $PythonW -ArgumentList "`"$Script`"" -WorkingDirectory $Mappe }
