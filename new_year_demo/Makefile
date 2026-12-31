SHELL := cmd.exe
PYTHON ?= $(if $(wildcard ../.venv/Scripts/python.exe),..\.venv\Scripts\python.exe,python)
DEVECTOR ?= $(shell powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('DEVECTOR','User')")
FDD := $(subst /,\,$(CURDIR))\new_year.fdd

.PHONY: fdd run
fdd:
	"$(PYTHON)" build.py

run: fdd
	@if not exist "$(DEVECTOR)" (echo Set DEVECTOR to the full path to devector.exe. & exit /b 1)
	"$(DEVECTOR)" -path "$(FDD)"
