# Bygger "Sagsarkiv - Tommestokken.exe" med PyInstaller og flytter genvejene over på den.
$ErrorActionPreference = "Continue"
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()

$Navn       = "Sagsarkiv - Tommestokken"
$Id         = "NyesteBilleder"
$Kilde      = Split-Path -Parent $MyInvocation.MyCommand.Path
$Mappe      = Join-Path $env:LOCALAPPDATA "Programs\$Id"
$StartMenu  = Join-Path ([Environment]::GetFolderPath("Programs")) "$Navn.lnk"
$Skrivebord = Join-Path ([Environment]::GetFolderPath("Desktop")) "$Navn.lnk"

function Besked($tekst, $knapper = "OK", $ikon = "Information") {
    return [System.Windows.Forms.MessageBox]::Show($tekst, "Lav $Navn.exe", $knapper, $ikon)
}

if (-not (Test-Path (Join-Path $Kilde "nyeste_billeder.py")) -or -not (Test-Path (Join-Path $Kilde "modeller"))) {
    Besked "Pak zip-filen ud først (højreklik > Udpak alle), og kør derefter Lav_exe.bat fra den udpakkede mappe." "OK" "Warning" | Out-Null
    exit 1
}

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
    Besked "Python blev ikke fundet.`n`nKør Installer.bat først - den installerer alt det, der skal bruges. Kør derefter Lav_exe.bat igen." "OK" "Warning" | Out-Null
    exit 1
}

$svar = Besked "Der bygges nu en .exe-fil af programmet.`n`nDet tager typisk 3-10 minutter, og vinduet med tekst skal bare have lov at arbejde.`n`nVil du fortsætte?" "YesNo" "Question"
if ($svar -ne "Yes") { exit 0 }

# --- pakker ---
Write-Host ""
Write-Host "1/4  Installerer byggeværktøj og pakker..." -ForegroundColor Cyan
$Pakker = @("pyinstaller", "pillow", "pillow-heif", "numpy", "opencv-python", "pypdfium2", "pypdf",
            "winrt-runtime", "winrt-Windows.Foundation", "winrt-Windows.Foundation.Collections",
            "winrt-Windows.Media.Ocr", "winrt-Windows.Globalization", "winrt-Windows.Graphics.Imaging",
            "winrt-Windows.Storage.Streams")
foreach ($p in $Pakker) {
    & $Python -m pip install --upgrade --disable-pip-version-check $p 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { & $Python -m pip install --user --upgrade --disable-pip-version-check $p 2>$null | Out-Null }
}
& $Python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Besked "Byggeværktøjet (PyInstaller) kunne ikke installeres. Tjek at du er på internettet, og prøv igen." "OK" "Error" | Out-Null
    exit 1
}

# --- byg ---
Write-Host "2/4  Bygger $Navn.exe (det tager et par minutter)..." -ForegroundColor Cyan
$Byg = Join-Path $env:TEMP "NyesteBilleder_byg"
Remove-Item $Byg -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $Byg | Out-Null
Copy-Item (Join-Path $Kilde "nyeste_billeder.py") $Byg -Force
Copy-Item (Join-Path $Kilde "ikon.ico") $Byg -Force
Copy-Item (Join-Path $Kilde "modeller") $Byg -Recurse -Force

$Argumenter = @("-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
                "--name", $Navn, "--icon", "ikon.ico",
                "--add-data", "ikon.ico;.", "--add-data", "modeller;modeller",
                "--hidden-import", "PIL._tkinter_finder")
# medtag kun pakker der faktisk er installeret
foreach ($m in @("pillow_heif", "pypdfium2", "pypdfium2_raw", "winrt")) {   # opencv klares af PyInstallers egen hook
    & $Python -c "import $m" 2>$null
    if ($LASTEXITCODE -eq 0) { $Argumenter += @("--collect-all", $m) }
}
$Argumenter += "nyeste_billeder.py"

Push-Location $Byg
& $Python @Argumenter
$byg_ok = $LASTEXITCODE -eq 0
Pop-Location

$Dist = Join-Path $Byg "dist\$Navn"
$Exe  = Join-Path $Dist "$Navn.exe"
if (-not $byg_ok -or -not (Test-Path $Exe)) {
    Besked "Byggeriet mislykkedes.`n`nRul op i det sorte vindue og se fejlen - eller send et billede af den, så kan den rettes." "OK" "Error" | Out-Null
    exit 1
}

# --- selvtest ---
Write-Host "3/4  Tester $Navn.exe..." -ForegroundColor Cyan
$TestFil = Join-Path $Byg "selvtest.json"
$proc = Start-Process -FilePath $Exe -ArgumentList @("--selvtest", "`"$TestFil`"") -Wait -PassThru
$resultat = ""
if (Test-Path $TestFil) {
    $data = Get-Content $TestFil -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($e in $data.PSObject.Properties) {
        $tegn = if ($e.Value -eq "ok") { "OK   " } else { "!!   " }
        $resultat += "$tegn$($e.Name): $($e.Value)`n"
    }
}
if ($proc.ExitCode -ne 0 -or -not $resultat) {
    Besked "Exe-filen blev bygget, men selvtesten fejlede:`n`n$resultat`nGenvejene er IKKE ændret - programmet virker som før." "OK" "Warning" | Out-Null
    exit 1
}

# --- installér ---
Write-Host "4/4  Installerer..." -ForegroundColor Cyan
$AppMappe = Join-Path $Mappe "app"
Remove-Item $AppMappe -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path $Mappe | Out-Null
Copy-Item $Dist $AppMappe -Recurse -Force
$NyExe = Join-Path $AppMappe "$Navn.exe"

$shell = New-Object -ComObject WScript.Shell
function Lav-Genvej($sti) {
    $g = $shell.CreateShortcut($sti)
    $g.TargetPath = $NyExe
    $g.Arguments = ""
    $g.WorkingDirectory = $AppMappe
    $g.IconLocation = "$NyExe,0"
    $g.Description = "Billeder, følgesedler og sager – samlet ét sted"
    $g.Save()
}
Lav-Genvej $StartMenu

# fjern genveje fra før programmet skiftede navn
foreach ($gl in @((Join-Path ([Environment]::GetFolderPath("Programs")) "Nyeste billeder.lnk"),
                  (Join-Path ([Environment]::GetFolderPath("Desktop")) "Nyeste billeder.lnk"))) {
    Remove-Item $gl -Force -ErrorAction SilentlyContinue
}
if (Test-Path $Skrivebord) {
    Lav-Genvej $Skrivebord
} else {
    $svar = Besked "Vil du have et ikon på skrivebordet?" "YesNo" "Question"
    if ($svar -eq "Yes") { Lav-Genvej $Skrivebord }
}
$Reg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Id"
if (Test-Path $Reg) { Set-ItemProperty $Reg -Name DisplayIcon -Value $NyExe }

$svar = Besked "$Navn.exe er klar!`n`nSelvtest:`n$resultat`nGenvejene i Start-menuen og på skrivebordet starter nu .exe-filen.`n`nVil du også have en zip-fil med programmet på skrivebordet, så du kan give det til en anden pc (der behøver ikke være Python på den)?" "YesNo" "Information"
if ($svar -eq "Yes") {
    Write-Host "Laver zip-fil..." -ForegroundColor Cyan
    $Zip = Join-Path ([Environment]::GetFolderPath("Desktop")) "$Navn (exe).zip"
    Remove-Item $Zip -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path $AppMappe -DestinationPath $Zip
    Besked "Zip-filen ligger på skrivebordet:`n$Zip`n`nPå den anden pc: pak den ud og dobbeltklik på '$Navn.exe'." | Out-Null
}
Remove-Item $Byg -Recurse -Force -ErrorAction SilentlyContinue
Start-Process $NyExe -WorkingDirectory $AppMappe
