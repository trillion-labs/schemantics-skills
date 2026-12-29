@echo off
uv run --quiet --frozen --no-dev --project "%~dp0.." schemantics-skills %*
