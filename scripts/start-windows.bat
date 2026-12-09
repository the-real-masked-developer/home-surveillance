@echo off
rem Lancement manuel avec console (pratique pour voir les messages).
cd /d "%~dp0.."
.venv\Scripts\python.exe -m homesurv %*
pause
