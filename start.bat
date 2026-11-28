@echo off
cd /d "%~dp0"
where ffprobe >nul 2>nul || echo [Tip] ffmpeg niet gevonden (nodig voor video-analyse, kapot-controle en CD rippen):  winget install Gyan.FFmpeg
where fpcalc >nul 2>nul || echo [Info] fpcalc voor muziekherkenning wordt bij eerste gebruik automatisch gedownload.
python -m pip install -q -r requirements.txt
pythonw mediasorteer.py
