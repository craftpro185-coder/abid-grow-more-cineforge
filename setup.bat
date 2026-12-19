@echo off
title Abid Grow More CineForge - Setup
cd /d "%~dp0"
echo ============================================================
echo   Abid Grow More CineForge - One-Click Setup
echo   Ye setup sirf pehli dafa chalana hai. Dobara chalana bhi
echo   safe hai, jo cheez pehle se hai woh dobara nahi hogi.
echo ============================================================
echo.

rem ---------- 1) Python check / install ----------
set "PYCMD="
py -3 --version >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
  python --version >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
  echo [1/4] Python nahi mila. winget se auto-install ki koshish ho rahi hai...
  where winget >nul 2>nul
  if errorlevel 1 (
    echo.
    echo [ERROR] Is Windows par winget bhi nahi hai, is liye Python auto-install nahi ho sakta.
    echo Sirf ye ek kaam aap ko khud karna hoga:
    echo   1. https://www.python.org/downloads/ se Python download karein
    echo   2. Install karte waqt "Add Python to PATH" wala box tick karein
    echo   3. Phir setup.bat dobara chalayein
    pause
    exit /b 1
  )
  winget install --id Python.Python.3.12 --exact --silent --accept-package-agreements --accept-source-agreements
  echo.
  echo Python install ho gaya hai. Ab is window ko band karke setup.bat DOBARA chalayein
  echo taake Windows naye Python ko pehchan sake.
  pause
  exit /b 0
)
echo [1/4] Python mil gaya: %PYCMD%

rem ---------- 2) Virtual environment ----------
if exist ".venv\Scripts\python.exe" (
  echo [2/4] Virtual environment pehle se bana hua hai.
) else (
  echo [2/4] Virtual environment ban raha hai...
  %PYCMD% -m venv .venv
  if errorlevel 1 (
    echo [ERROR] Virtual environment nahi ban saka.
    pause
    exit /b 1
  )
)

rem ---------- 3) Packages ----------
echo [3/4] Zaroori packages install ho rahe hain ^(Pillow, edge-tts^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Packages install nahi hue. Internet check karke setup.bat dobara chalayein.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -c "import PIL, edge_tts; print('Packages confirm ho gaye: Pillow + edge-tts')"
if errorlevel 1 (
  echo [ERROR] Packages install ho kar bhi confirm nahi hue. Internet check karke setup.bat dobara chalayein.
  pause
  exit /b 1
)

rem ---------- 4) FFmpeg ----------
if exist "bin\ffmpeg.exe" (
  echo [4/4] FFmpeg tool ke bin folder mein pehle se mojood hai.
  goto :done
)
where ffmpeg >nul 2>nul
if not errorlevel 1 (
  echo [4/4] FFmpeg system par pehle se install hai.
  goto :done
)
echo [4/4] FFmpeg nahi mila. Portable FFmpeg auto-download ho raha hai ^(~80 MB, sirf ek dafa^)...
if not exist "bin" mkdir "bin"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop'; try { Invoke-WebRequest -Uri 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip' -OutFile 'bin\ffmpeg.zip'; Expand-Archive -Path 'bin\ffmpeg.zip' -DestinationPath 'bin\_extract' -Force; $ff = Get-ChildItem -Path 'bin\_extract' -Recurse -Filter 'ffmpeg.exe' | Select-Object -First 1; $fp = Get-ChildItem -Path 'bin\_extract' -Recurse -Filter 'ffprobe.exe' | Select-Object -First 1; Copy-Item $ff.FullName 'bin\ffmpeg.exe' -Force; Copy-Item $fp.FullName 'bin\ffprobe.exe' -Force; Remove-Item 'bin\ffmpeg.zip' -Force; Remove-Item 'bin\_extract' -Recurse -Force; Write-Host 'FFmpeg download mukammal.' } catch { Write-Host ('Download fail: ' + $_.Exception.Message); exit 1 }"
if errorlevel 1 (
  echo.
  echo [ERROR] FFmpeg auto-download nahi ho saka ^(internet ya site ka masla ho sakta hai^).
  echo Manual tareeqa:
  echo   1. https://www.gyan.dev/ffmpeg/builds/ se "ffmpeg-release-essentials.zip" download karein
  echo   2. Zip khol kar andar "bin" folder se ffmpeg.exe aur ffprobe.exe
  echo      is tool ke "bin" folder mein copy kar dein
  echo   3. Phir start.bat chalayein
  pause
  exit /b 1
)

:done
echo.
echo ============================================================
echo   Setup mukammal! Ab start.bat par double-click karein,
echo   browser khud khul jayega.
echo ============================================================
pause
