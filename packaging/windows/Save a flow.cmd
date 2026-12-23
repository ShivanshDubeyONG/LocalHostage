@echo off
rem Asks for one interaction and saves it where the dashboard looks for flows.
title LocalHostage - Save a flow
if not exist "%USERPROFILE%\LocalHostage" mkdir "%USERPROFILE%\LocalHostage"
cd /d "%USERPROFILE%\LocalHostage"
"%~dp0LocalHostage.exe" save-flow
echo.
pause
