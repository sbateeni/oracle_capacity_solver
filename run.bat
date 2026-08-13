@echo off
setlocal EnableExtensions
REM Oracle ARM capacity launcher (ASCII only for CMD compatibility)
REM From PowerShell use: .\run.bat   or   cmd /c run.bat

cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
  set "PY=%~dp0.venv\Scripts\python.exe"
) else (
  set "PY=python"
)

echo.
echo ============================================================
echo   Oracle ARM capacity (auto mode)
echo   Python path:
echo   %PY%
echo   Fully automatic discovery and retry loop
echo ============================================================
echo.

"%PY%" "%~dp0auto_run.py" %*
set "EXITCODE=%ERRORLEVEL%"

echo.
if "%EXITCODE%"=="0" goto success
goto failure

:success
echo ------------------------------------------------------------
echo   SUCCESS - script finished with exit code 0
echo   Open Oracle Cloud Console - Compute - Instances
echo ------------------------------------------------------------
goto endbat

:failure
echo ------------------------------------------------------------
echo   STOPPED - exit code was %EXITCODE%
echo   Read messages above, then run run.bat again if needed
echo ------------------------------------------------------------

:endbat
echo.
pause
endlocal
exit /b %EXITCODE%
