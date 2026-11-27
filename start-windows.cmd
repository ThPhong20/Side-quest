@echo off
setlocal
py -3 "%~dp0clipboardSync.py" --native --open-pairing
if errorlevel 1 pause
