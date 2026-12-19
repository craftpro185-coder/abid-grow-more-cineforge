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
rem Pehle check: tool ke bin folder mein hai aur chal bhi raha hai?
if exist "bin\ffmpeg.exe" if exist "bin\ffprobe.exe" goto :ffmpeg_verify_local
goto :ffmpeg_check_system

:ffmpeg_verify_local
"bin\ffmpeg.exe" -version >nul 2>nul
if errorlevel 1 goto :ffmpeg_redownload
"bin\ffprobe.exe" -version >nul 2>nul
if errorlevel 1 goto :ffmpeg_redownload
echo [4/4] FFmpeg tool ke bin folder mein pehle se mojood hai aur chal raha hai.
goto :done

:ffmpeg_redownload
echo [4/4] FFmpeg ki file hai lekin chal nahi rahi. Dobara download hoga...
goto :ffmpeg_download

:ffmpeg_check_system
where ffmpeg >nul 2>nul
if errorlevel 1 goto :ffmpeg_download
where ffprobe >nul 2>nul
if errorlevel 1 goto :ffmpeg_download
ffmpeg -version >nul 2>nul
if errorlevel 1 goto :ffmpeg_download
echo [4/4] FFmpeg system par pehle se install hai aur chal raha hai.
goto :done

:ffmpeg_download
echo [4/4] FFmpeg nahi mila. Portable FFmpeg auto-download ho raha hai.
echo       Takreeban 80 MB hai, sirf ek dafa download hoga.
echo       Internet on rakhein aur is window ko band na karein.
if not exist "bin" mkdir "bin"
call :try_ffmpeg_download "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" "gyan.dev se"
if not errorlevel 1 goto :done
echo.
echo Pehli koshish nakaam hui. Doosri jagah se koshish ho rahi hai...
call :try_ffmpeg_download "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" "GitHub BtbN se"
if not errorlevel 1 goto :done
echo.
echo [ERROR] FFmpeg auto-download nahi ho saka. Internet check karke
echo setup dobara chalayein - aksar doosri dafa ho jata hai.
echo.
echo Agar phir bhi na ho to manual tareeqa:
echo   1. https://www.gyan.dev/ffmpeg/builds/ se "ffmpeg-release-essentials.zip" download karein
echo   2. Zip khol kar andar "bin" folder se ffmpeg.exe aur ffprobe.exe
echo      is tool ke "bin" folder mein copy kar dein
echo   3. Phir start.bat chalayein
pause
exit /b 1

:done
echo.
echo ============================================================
echo   Setup mukammal! Ab start.bat par double-click karein,
echo   browser khud khul jayega.
echo ============================================================
if "%~1"=="nopause" exit /b 0
pause
exit /b 0

rem ---------- FFmpeg download ki ek koshish ----------
rem %~1 = zip ka URL, %~2 = naam jo screen par dikhega
:try_ffmpeg_download
echo   Koshish: FFmpeg %~2 download ho raha hai...
if exist "bin\ffmpeg.zip" del /q "bin\ffmpeg.zip" >nul 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%~1' -OutFile 'bin\ffmpeg.zip' -UseBasicParsing"
if not errorlevel 1 goto :extract_ffmpeg
echo   PowerShell download nakaam. curl se koshish ho rahi hai...
where curl.exe >nul 2>nul
if errorlevel 1 exit /b 1
rem Fast-fail: server 503 de ya download ruk jaye to 10 minute intezaar nahi,
rem foran fail ho kar agli koshish (doosri jagah) shuru ho jati hai.
curl.exe -L --fail --retry 2 --retry-delay 5 --retry-max-time 30 --connect-timeout 20 --speed-time 30 --speed-limit 10240 -o "bin\ffmpeg.zip" "%~1"
if errorlevel 1 exit /b 1

:extract_ffmpeg
echo   Download ho gaya. Ab FFmpeg nikala ja raha hai...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; if (Test-Path 'bin\_extract') { Remove-Item 'bin\_extract' -Recurse -Force }; Expand-Archive -Path 'bin\ffmpeg.zip' -DestinationPath 'bin\_extract' -Force; $ff = Get-ChildItem -Path 'bin\_extract' -Recurse -Filter 'ffmpeg.exe' | Select-Object -First 1; $fp = Get-ChildItem -Path 'bin\_extract' -Recurse -Filter 'ffprobe.exe' | Select-Object -First 1; if (-not $ff -or -not $fp) { throw 'zip mein ffmpeg.exe/ffprobe.exe nahi mila' }; Copy-Item $ff.FullName 'bin\ffmpeg.exe' -Force; Copy-Item $fp.FullName 'bin\ffprobe.exe' -Force; Remove-Item 'bin\ffmpeg.zip' -Force; Remove-Item 'bin\_extract' -Recurse -Force"
if errorlevel 1 exit /b 1
"bin\ffmpeg.exe" -version >nul 2>nul
if errorlevel 1 exit /b 1
"bin\ffprobe.exe" -version >nul 2>nul
if errorlevel 1 exit /b 1
echo   FFmpeg download aur confirm ho gaya.
exit /b 0
