@echo off
rem Editors: team add Ravi  ^|  team list  ^|  team remove Ravi
uv run --project "%~dp0server" python -m hfpipe.team %*
