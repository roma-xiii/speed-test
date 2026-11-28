ifeq ($(OS),Windows_NT)
SYSTEM_PYTHON ?= py -3
VENV_PYTHON := .venv/Scripts/python.exe
else
SYSTEM_PYTHON ?= python3
VENV_PYTHON := .venv/bin/python
endif

# URL передаётся процессу через окружение. Пользовательское значение
# SPEED_TEST_URL очищается, если URL явно не задан в make-команде.
ifeq ($(origin URL),command line)
export SPEED_TEST_URL = $(URL)
else
export SPEED_TEST_URL :=
endif
export SPEED_TEST_MAKE_RUN := 1

VENV_TARGET := $(VENV_PYTHON)
INSTALL_STAMP := .venv/.requirements.stamp
DEV_STAMP := .venv/.requirements-dev.stamp

.PHONY: install run check

install: $(INSTALL_STAMP)

$(VENV_TARGET):
	$(SYSTEM_PYTHON) -m venv .venv

$(INSTALL_STAMP): requirements.txt $(VENV_TARGET)
	$(VENV_PYTHON) -m pip install -r requirements.txt
	$(VENV_PYTHON) -c "from pathlib import Path; Path('.venv/.requirements.stamp').touch()"

$(DEV_STAMP): requirements-dev.txt requirements.txt $(VENV_TARGET)
	$(VENV_PYTHON) -m pip install -r requirements-dev.txt
	$(VENV_PYTHON) -c "from pathlib import Path; Path('.venv/.requirements-dev.stamp').touch()"

run: install
	$(VENV_PYTHON) src/speed_test.py

check: $(DEV_STAMP)
	cd src && ../$(VENV_PYTHON) -m mypy --strict speed_test.py text_view.py rich_view.py downloader.py models.py tests
	$(VENV_PYTHON) -m unittest discover -s src -t src
