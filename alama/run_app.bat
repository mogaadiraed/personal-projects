@echo off
rem Starts the Alama app (http://localhost:8501). Streamlit must be started from this folder so it finds .streamlit\config.toml
cd /d "%~dp0"
python -m streamlit run app.py
pause
