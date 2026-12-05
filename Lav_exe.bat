@echo off
title Laver Sagsarkiv - Tommestokken.exe
echo Laver "Sagsarkiv - Tommestokken.exe" - vent venligst...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0lav_exe.ps1"
if errorlevel 1 pause
