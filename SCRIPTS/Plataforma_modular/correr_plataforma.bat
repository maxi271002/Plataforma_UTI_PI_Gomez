@echo off
REM Abre la central modular con el estilo visual nuevo. Usa la plataforma_uti.db de esta carpeta (la de siempre).
cd /d "%~dp0"
streamlit run Interfaz_uti_db.py
pause
