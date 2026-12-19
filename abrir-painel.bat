@echo off
cd /d "%~dp0"
echo Iniciando o painel... (feche esta janela para parar)
start "" http://127.0.0.1:8765
python servidor.py 8765
pause
