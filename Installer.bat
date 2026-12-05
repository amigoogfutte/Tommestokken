@echo off
title Installerer Sagsarkiv - Tommestokken
echo Installerer "Sagsarkiv - Tommestokken" - vent venligst...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer.ps1"
if errorlevel 1 pause
