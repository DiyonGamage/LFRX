@echo off
setlocal
:menu
echo.
echo   LFRX  /  mini-SWE-agent
echo   OpenCode  /  DeepSeek V4.1 Flash Free  /  max
echo.
echo   1. Test DeepSeek on a temporary coding task
echo   2. Work on a project
echo   3. Check the model listing without using quota
echo   4. Exit
echo.
echo   Options 1 and 2 allow one retry after a rate limit.
echo   OpenCode sets the wait, up to 2 hours. Ctrl+C cancels.
choice /c 1234 /n /m "  Choose 1-4: "
if errorlevel 4 exit /b
if errorlevel 3 goto catalog
if errorlevel 2 goto task
if not errorlevel 1 exit /b
"%~dp0LFRX.exe" --test-agent --wait
goto menu
:task
"%~dp0LFRX.exe" --interactive --wait
goto menu
:catalog
"%~dp0LFRX.exe" --catalog
goto menu
