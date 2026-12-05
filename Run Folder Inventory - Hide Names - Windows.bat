@echo off
setlocal
title Folder Inventory (names hidden)

rem  Double-click: scans the folder this file is sitting in
rem  (if the tool is on its own in a folder, it asks which folder to scan).
rem  Drag a folder onto this file: scans that folder instead.
rem  Read-only - nothing is moved, changed or deleted.
rem  This copy HIDES folder and file names in the report (shows IDs instead).

set "TOOL=%~dp0folder_inventory.py"
set "FOLDER_INVENTORY_LAUNCHER=%~nx0"
set "EXTRA=--hide-names"
set "TARGET=%~1"
if not defined TARGET goto check
if "%TARGET:~-1%"=="\" set "TARGET=%TARGET%."

:check
if not exist "%TOOL%" goto notool

set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if defined PY goto run
python --version >nul 2>&1
if not errorlevel 1 set "PY=python"
if defined PY goto run
goto nopython

:run
if defined TARGET goto runtarget
%PY% "%TOOL%" %EXTRA%
goto finish

:runtarget
%PY% "%TOOL%" "%TARGET%" %EXTRA%

:finish
echo.
pause
exit /b 0

:notool
echo.
echo  The file "folder_inventory.py" must be in the same folder as this launcher.
echo  Copy both files (and keep them together), then try again.
echo.
pause
exit /b 1

:nopython
echo.
echo  This tool needs Python, a free program from python.org. One-time setup:
echo.
echo    1. Your web browser will now open the Python download page.
echo    2. Click the big yellow "Download Python" button.
echo    3. Open the file you downloaded (it is in your Downloads folder).
echo    4. Tick "Add python.exe to PATH" at the bottom, then click "Install Now".
echo    5. When it says "Setup was successful", close it.
echo    6. Double-click this launcher again.
echo.
start "" "https://www.python.org/downloads/"
pause
exit /b 1
