@echo off
title Abid Grow More CineForge - HD Video Maker
cd /d "%~dp0"
echo ============================================================
echo   Abid Grow More CineForge - HD Video Maker
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Pehli dafa setup chalna hai, khud-ba-khud start ho raha hai...
  call setup.bat
  if not exist ".venv\Scripts\python.exe" (
    echo Setup mukammal nahi hua. Upar wala message parh kar dobara try karein.
    pause
    exit /b 1
  )
)

rem Packages check: agar adhooray hain to setup khud dobara chalega
".venv\Scripts\python.exe" -c "import PIL, edge_tts" >nul 2>nul
if errorlevel 1 (
  echo Kuch packages adhooray install hue thay. Setup dobara chal raha hai...
  echo Internet on rakhein aur window band na karein.
  call setup.bat
  ".venv\Scripts\python.exe" -c "import PIL, edge_tts" >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Packages phir bhi install nahi hue. Is window ka screenshot bhej dein.
    pause
    exit /b 1
  )
)

echo Tool start ho raha hai... Browser khud khul jayega.
echo Band karne ke liye is window mein Ctrl+C dabayein.
echo.
".venv\Scripts\python.exe" app.py
pause
