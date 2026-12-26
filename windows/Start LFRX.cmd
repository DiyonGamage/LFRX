@echo off
setlocal
:menu
echo.
echo   LFRX  /  mini-SWE-agent
echo.
echo   1. Local AI - Qwen Coder on this PC, no account or quota
echo   2. OpenCode Free - prefers DeepSeek, subject to limits
echo   3. Test local AI
echo   4. Test OpenCode Free
echo   5. List free OpenCode models
echo   6. Exit
echo.
choice /c 123456 /n /m "  Choose 1-6: "
if errorlevel 6 exit /b
if errorlevel 5 goto catalog
if errorlevel 4 goto onlinecheck
if errorlevel 3 goto localcheck
if errorlevel 2 goto online
if not errorlevel 1 exit /b
"%~dp0LFRX.exe" --interactive --local
goto menu
:online
"%~dp0LFRX.exe" --interactive
goto menu
:localcheck
"%~dp0LFRX.exe" --local --check
goto menu
:onlinecheck
"%~dp0LFRX.exe" --check
goto menu
:catalog
"%~dp0LFRX.exe" --catalog
goto menu
