@echo off
title Abid Grow More CineForge - HD Video Maker
cd /d "%~dp0"
echo ============================================================
echo   Abid Grow More CineForge - HD Video Maker
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Pehli dafa setup chalna hai, khud-ba-khud start ho raha hai...
  call setup.bat nopause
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
  call setup.bat nopause
  ".venv\Scripts\python.exe" -c "import PIL, edge_tts" >nul 2>nul
  if errorlevel 1 (
    echo [ERROR] Packages phir bhi install nahi hue. Is window ka screenshot bhej dein.
    pause
    exit /b 1
  )
)

rem FFmpeg check: na ho to tool khaali start nahi hoga, setup khud chalega
if exist "bin\ffmpeg.exe" if exist "bin\ffprobe.exe" goto :ffmpeg_ok
where ffmpeg >nul 2>nul
if errorlevel 1 goto :ffmpeg_missing
where ffprobe >nul 2>nul
if errorlevel 1 goto :ffmpeg_missing
goto :ffmpeg_ok

:ffmpeg_missing
echo.
echo FFmpeg nahi hai - video bananay ke liye ye lazmi hai.
echo Setup khud chal raha hai aur FFmpeg download kar dega.
echo Internet on rakhein aur is window ko band na karein.
echo.
call setup.bat nopause
if exist "bin\ffmpeg.exe" if exist "bin\ffprobe.exe" goto :ffmpeg_ok
where ffmpeg >nul 2>nul
if errorlevel 1 goto :ffmpeg_still_missing
where ffprobe >nul 2>nul
if errorlevel 1 goto :ffmpeg_still_missing
goto :ffmpeg_ok

:ffmpeg_still_missing
echo.
echo [ERROR] FFmpeg phir bhi nahi mila, is liye tool start nahi kiya gaya.
echo Internet check karke setup par double-click karein aur setup
echo mukammal honay dein. Phir start dobara chalayein.
echo Agar phir bhi yehi aaye to is window ka screenshot bhej dein.
pause
exit /b 1

:ffmpeg_ok
echo Tool start ho raha hai... Browser khud khul jayega.
echo Band karne ke liye is window mein Ctrl+C dabayein.
echo.
".venv\Scripts\python.exe" app.py
pause
