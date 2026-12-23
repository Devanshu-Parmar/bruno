# ============================================================
# BRUNO — Makefile
# ============================================================

.PHONY: help install setup-ollama download-models test-audio run run-cli run-dashboard clean reset

PYTHON := python3
PIP := pip3
VENV := venv
SHELL := /bin/bash

# Colors
GREEN  := \033[0;32m
YELLOW := \033[0;33m
RED    := \033[0;31m
CYAN   := \033[0;36m
NC     := \033[0m

help: ## Show this help
	@echo ""
	@echo "$(CYAN)╔══════════════════════════════════════════╗$(NC)"
	@echo "$(CYAN)║         BRUNO — AI Assistant             ║$(NC)"
	@echo "$(CYAN)╚══════════════════════════════════════════╝$(NC)"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'
	@echo ""

install: ## Full installation (venv + deps + system packages)
	@echo "$(CYAN)[BRUNO]$(NC) Starting full installation..."
	@chmod +x install.sh
	@./install.sh

setup-ollama: ## Install and configure Ollama
	@echo "$(CYAN)[BRUNO]$(NC) Setting up Ollama..."
	@chmod +x scripts/setup_ollama.sh
	@./scripts/setup_ollama.sh

download-models: ## Download all AI models
	@echo "$(CYAN)[BRUNO]$(NC) Downloading models..."
	@chmod +x scripts/download_models.sh
	@./scripts/download_models.sh

test-audio: ## Test microphone and speaker
	@echo "$(CYAN)[BRUNO]$(NC) Testing audio devices..."
	@$(VENV)/bin/python scripts/test_microphone.py
	@$(VENV)/bin/python scripts/test_speaker.py

run: ## Launch BRUNO (full voice mode)
	@echo "$(CYAN)[BRUNO]$(NC) Starting BRUNO..."
	@chmod +x run.sh
	@./run.sh

run-cli: ## Launch BRUNO in CLI-only mode
	@$(VENV)/bin/python main.py --mode cli

run-dashboard: ## Launch BRUNO with web dashboard
	@$(VENV)/bin/python main.py --mode dashboard

run-voice: ## Launch BRUNO in voice-only mode
	@$(VENV)/bin/python main.py --mode voice

test: ## Run all tests
	@$(VENV)/bin/pytest tests/ -v --tb=short

test-cov: ## Run tests with coverage
	@$(VENV)/bin/pytest tests/ -v --cov=. --cov-report=html

lint: ## Lint the code
	@$(VENV)/bin/python -m py_compile main.py
	@echo "$(GREEN)[BRUNO]$(NC) Lint passed"

clean: ## Remove temp files and caches
	@find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@rm -rf .pytest_cache htmlcov 2>/dev/null || true
	@echo "$(GREEN)[BRUNO]$(NC) Cleaned"

reset: ## Full reset (delete all data, models, venv)
	@echo "$(RED)[BRUNO]$(NC) WARNING: This will delete all data!"
	@read -p "Are you sure? (y/N): " confirm && [ "$$confirm" = "y" ] || exit 1
	@rm -rf $(VENV) data/ memory/db/chroma/* memory/db/sqlite/* logs/
	@echo "$(GREEN)[BRUNO]$(NC) Reset complete"

status: ## Check system status
	@echo "$(CYAN)╔══════════════════════════════════════════╗$(NC)"
	@echo "$(CYAN)║         BRUNO — System Status            ║$(NC)"
	@echo "$(CYAN)╚══════════════════════════════════════════╝$(NC)"
	@echo ""
	@echo -n "  Python:     " && $(PYTHON) --version 2>/dev/null || echo "$(RED)NOT FOUND$(NC)"
	@echo -n "  Venv:       " && ([ -d $(VENV) ] && echo "$(GREEN)OK$(NC)" || echo "$(RED)NOT FOUND$(NC)")
	@echo -n "  Ollama:     " && (command -v ollama &>/dev/null && echo "$(GREEN)OK$(NC)" || echo "$(RED)NOT FOUND$(NC)")
	@echo -n "  FFmpeg:     " && (command -v ffmpeg &>/dev/null && echo "$(GREEN)OK$(NC)" || echo "$(RED)NOT FOUND$(NC)")
	@echo -n "  PortAudio:  " && (pkg-config --exists portaudio-2.0 2>/dev/null && echo "$(GREEN)OK$(NC)" || echo "$(YELLOW)CHECK MANUALLY$(NC)")
	@echo ""