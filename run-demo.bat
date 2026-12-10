@echo off
REM Try Media Manager on this PC with the fake test library. Needs Python 3.11+ (python.org, tick "Add to PATH").
setlocal
cd /d "%~dp0"
where python >nul 2>nul || (echo Python not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH". & pause & exit /b 1)

if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv || (pause & exit /b 1)
)
call .venv\Scripts\activate.bat
echo Installing the app...
python -m pip install -q --upgrade pip
python -m pip install -q -e . || (pause & exit /b 1)

if "%1"=="fresh" if exist test-media rmdir /s /q test-media
if not exist test-media\expected.json (
  echo Generating fake test media...
  python tools\gen_test_media.py test-media || (pause & exit /b 1)
  python tools\catalog_from_expected.py test-media\expected.json test-media\catalog.json
)

set MM_SOURCE_DIRS=%CD%\test-media\source
set MM_MOVIES_DIR=%CD%\test-media\destination\Movies
set MM_TV_DIR=%CD%\test-media\destination\TV Shows
set MM_CONFIG_DIR=%CD%\test-media\config
set MM_FAKE_CATALOG=%CD%\test-media\catalog.json

echo.
echo Real sites are used once you add keys in Settings (TVmaze for TV needs none);
echo the offline demo catalog fills in for anything without a site.
echo Open http://localhost:8080 in your browser. The first visit asks you to create a login.
echo Press Ctrl+C here to stop.
echo To start again from an untouched library: run-demo.bat fresh
start "" http://localhost:8080
mediamgr serve --host 127.0.0.1 --port 8080
