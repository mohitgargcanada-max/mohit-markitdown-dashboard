@echo off
echo.
echo =========================================
echo   Installing MarkItDown Dashboard deps
echo =========================================
echo.

echo [1/4] markitdown (all formats)...
pip install "markitdown[all]" --quiet

echo [2/4] Flask...
pip install flask --quiet

echo [3/4] Whisper (audio/video transcription)...
pip install faster-whisper --quiet

echo [4/4] yt-dlp (YouTube support)...
pip install yt-dlp --quiet

echo.
echo =========================================
echo   Optional extras (for frame analysis):
echo   pip install scikit-image pytesseract
echo =========================================
echo.
echo All done! Now run: python app.py
echo.
pause
