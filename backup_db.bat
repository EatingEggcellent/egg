@echo off
set SOURCE=C:\Eggcellent\database.db
set BACKUP_DIR=C:\Eggcellent\backups

if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

:: Get current date and time for filename
for /f "tokens=1-3 delims=/" %%a in ("%date%") do set DATE=%%c-%%b-%%a
for /f "tokens=1-2 delims=:." %%a in ("%time: =0%") do set TIME=%%a%%b

set BACKUP_FILE=%BACKUP_DIR%\database_%DATE%_%TIME%.db

copy "%SOURCE%" "%BACKUP_FILE%"

:: Keep only the last 7 backups
set COUNT=0
for /f "delims=" %%f in ('dir /b /o-d "%BACKUP_DIR%\database_*.db"') do (
    set /a COUNT+=1
    if !COUNT! gtr 7 del "%BACKUP_DIR%\%%f"
)

echo Backup complete: %BACKUP_FILE%