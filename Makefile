SHELL := cmd.exe
PYTHON ?= $(if $(wildcard .venv/Scripts/python.exe),.venv\Scripts\python.exe,python)
DEVECTOR ?= $(shell powershell.exe -NoProfile -Command "[Environment]::GetEnvironmentVariable('DEVECTOR','User')")
HZ ?= 50
SYNTH ?= classic
STATIC ?= 0
ifneq ($(STATIC),0)
ifneq ($(STATIC),1)
$(error STATIC must be 0 or 1)
endif
endif
FDD := $(subst /,\,$(CURDIR))\v6turbosound\build\$(HZ)hz$(if $(filter 1,$(STATIC)),-static)$(if $(filter-out classic,$(SYNTH)),-$(SYNTH))\turbo.fdd

.PHONY: fdd run fdd100hz run100hz
fdd:
	"$(PYTHON)" v6turbosound\build.py --collection --hz "$(HZ)" --synth "$(SYNTH)" $(if $(filter 1,$(STATIC)),--static)

fdd100hz:
	$(MAKE) fdd HZ=100

run100hz:
	$(MAKE) run HZ=100

run: fdd
	@if not exist "$(DEVECTOR)" (echo Set DEVECTOR to the full path to devector.exe. & exit /b 1)
	"$(DEVECTOR)" -path "$(FDD)"
