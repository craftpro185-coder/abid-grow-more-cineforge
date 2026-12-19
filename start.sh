#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "FFmpeg nahi mila. Pehle FFmpeg install karein."; exit 1; }
python3 -m pip install -r requirements.txt
python3 app.py
