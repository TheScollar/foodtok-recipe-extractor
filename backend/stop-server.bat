@echo off
echo Stopping FoodTok Recipe Extractor backend (port 5000)...

rem Match on "listening" socket shape (local 127.0.0.1:5000, foreign 0.0.0.0:0)
rem instead of the state word, since that word is localized (e.g. German
rem "ABHOEREN" instead of "LISTENING") and a plain findstr misses it.
set FOUND=0
for /f "tokens=5" %%p in ('netstat -ano ^| findstr "127.0.0.1:5000" ^| findstr "0.0.0.0:0"') do (
    taskkill /F /PID %%p >nul 2>nul
    set FOUND=1
)

if "%FOUND%"=="1" (
    echo Stopped.
) else (
    echo Nothing was listening on port 5000 - backend was not running.
)

pause
