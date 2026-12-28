SHELL := cmd.exe
PYTHON ?= $(if $(wildcard .venv/Scripts/python.exe),.venv\Scripts\python.exe,python)
DEVECTOR ?= $(shell powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('DEVECTOR','User')")
FDD := $(subst /,\,$(CURDIR))\v6turbosound\build\turbo.fdd

.PHONY: fdd run fdd100hz run100hz
fdd:
	"$(PYTHON)" v6turbosound\build.py --collection

fdd100hz:
	"$(PYTHON)" v6turbosound100hz\build.py

run100hz: FDD := $(subst /,\,$(CURDIR))\v6turbosound100hz\build\turbo.fdd
run100hz: fdd100hz
run: fdd
run run100hz:
	@if not exist "$(DEVECTOR)" (echo Set DEVECTOR to the full path to devector.exe. & exit /b 1)
	"$(DEVECTOR)" -path "$(FDD)"
