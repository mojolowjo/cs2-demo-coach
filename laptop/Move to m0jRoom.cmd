@echo off
rem One-time move of CS2Room into m0jRoom (see move-to-m0jRoom.ps1). Opens its own window.
cd /d "%TEMP%"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0move-to-m0jRoom.ps1"
