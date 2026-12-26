@echo off
setlocal
set "INSTALL=%~1"
if not defined INSTALL if exist "%~dp0LFRX.exe" set "INSTALL=%~dp0."
if not defined INSTALL if exist "%~dp0..\LFRX\LFRX.exe" set "INSTALL=%~dp0..\LFRX"
if not defined INSTALL if exist "%~dp0..\LFRX-Windows-x64\LFRX\LFRX.exe" set "INSTALL=%~dp0..\LFRX-Windows-x64\LFRX"
if not defined INSTALL if exist "%~dp0..\LFRX.exe" set "INSTALL=%~dp0.."
if not defined INSTALL set /p "INSTALL=Paste the path of the folder containing LFRX.exe and press Enter  "
set "INSTALL=%INSTALL:"=%"
if not exist "%INSTALL%\runtime\python.exe" goto missing
if not exist "%INSTALL%\LFRX.exe" goto missing
"%INSTALL%\runtime\python.exe" -I -B -X utf8 "%~dp0bench.py" --lfrx-dir "%INSTALL%\."
goto end
:missing
echo Extract the whole Windows package first, then select the folder containing LFRX.exe.
:end
echo.
pause
