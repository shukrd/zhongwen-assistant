.PHONY: setup up api web test help

API_DIR := api
WEB_DIR := web
VENV := $(API_DIR)/.venv
UV := $(shell command -v uv 2>/dev/null)
PYTHON := $(VENV)/bin/python

help:
	@echo "Targets:"
	@echo "  make setup  — venv, API+dev deps, api/.env, npm install"
	@echo "  make up     — API (:8000) + web (:5173) together"
	@echo "  make api    — only FastAPI"
	@echo "  make web    — only Vite"
	@echo "  make test   — API pytest suite (LLM mocked)"

setup: $(VENV)/.installed $(API_DIR)/.env
	cd $(WEB_DIR) && npm install

$(VENV)/.installed: $(API_DIR)/requirements.txt $(API_DIR)/requirements-dev.txt
ifeq ($(UV),)
	test -d $(VENV) || python3 -m venv $(VENV)
	$(PYTHON) -m pip install -U pip
	$(PYTHON) -m pip install -r $(API_DIR)/requirements-dev.txt
else
	test -d $(VENV) || $(UV) venv $(VENV)
	$(UV) pip install -r $(API_DIR)/requirements-dev.txt --python $(PYTHON)
endif
	@touch $@

test: $(VENV)/.installed
	cd $(API_DIR) && .venv/bin/python -m pytest -q

$(API_DIR)/.env:
	@if [ -f .env ]; then cp .env $(API_DIR)/.env; \
	else cp .env.example $(API_DIR)/.env; \
	echo "Created $(API_DIR)/.env — fill in LLM_API_KEY, LLM_BASE_URL, LLM_MODEL"; fi

api: $(VENV)/.installed $(API_DIR)/.env
	cd $(API_DIR) && .venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

web:
	cd $(WEB_DIR) && npm run dev

up: $(VENV)/.installed $(API_DIR)/.env
	@echo "API http://localhost:8000  ·  Web http://localhost:5173  (Ctrl+C stops both)"
	@trap 'kill 0' EXIT INT TERM; \
	( cd $(API_DIR) && .venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 ) & \
	( cd $(WEB_DIR) && npm run dev ) & \
	wait
