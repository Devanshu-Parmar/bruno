#!/usr/bin/env bash
# ============================================================
# BRUNO — Ollama Setup Script
# Installs Ollama and downloads the required LLM
# ============================================================

set -e

CYAN='\033[0;36m'
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[0;33m'
BOLD='\033[1m'
NC='\033[0m'

echo ""
echo -e "${CYAN}${BOLD}[BRUNO] Ollama Setup${NC}"
echo ""

# ─── INSTALL OLLAMA ───
if command -v ollama &>/dev/null; then
    echo -e "${GREEN}✓${NC} Ollama already installed: $(ollama --version 2>/dev/null || echo 'version unknown')"
else
    echo -e "${CYAN}→${NC} Installing Ollama..."
    
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        curl -fsSL https://ollama.com/install.sh | sh
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        if command -v brew &>/dev/null; then
            brew install ollama
        else
            echo -e "${RED}✗${NC} Install Homebrew first, or download Ollama from https://ollama.com"
            exit 1
        fi
    else
        echo -e "${RED}✗${NC} Please install Ollama manually: https://ollama.com/download"
        exit 1
    fi
    
    echo -e "${GREEN}✓${NC} Ollama installed"
fi

# ─── START OLLAMA ───
echo -e "${CYAN}→${NC} Ensuring Ollama service is running..."

if curl -s http://localhost:11434/api/tags &>/dev/null; then
    echo -e "${GREEN}✓${NC} Ollama is already running"
else
    echo -e "${CYAN}→${NC} Starting Ollama..."
    
    # Try systemd first
    if command -v systemctl &>/dev/null; then
        sudo systemctl start ollama 2>/dev/null || ollama serve &>/dev/null &
    else
        ollama serve &>/dev/null &
    fi
    
    # Wait for it to be ready
    echo -n "  Waiting for Ollama"
    for i in {1..30}; do
        if curl -s http://localhost:11434/api/tags &>/dev/null; then
            echo ""
            echo -e "${GREEN}✓${NC} Ollama is running"
            break
        fi
        echo -n "."
        sleep 1
    done
    
    if ! curl -s http://localhost:11434/api/tags &>/dev/null; then
        echo ""
        echo -e "${RED}✗${NC} Ollama failed to start. Try manually: ollama serve"
        exit 1
    fi
fi

# ─── PULL MODELS ───
echo ""
echo -e "${CYAN}${BOLD}Downloading LLM Models${NC}"
echo -e "${YELLOW}Note: This requires internet and may take 10-30 minutes${NC}"
echo ""

# Primary model — good balance of speed and quality
echo -e "${CYAN}→${NC} Pulling llama3.1:8b (primary model, ~4.7GB)..."
ollama pull llama3.1:8b

echo -e "${GREEN}✓${NC} llama3.1:8b downloaded"

# Optional: smaller model for faster responses
echo ""
read -p "  Download smaller/faster model too (llama3.2:3b, ~2GB)? [y/N]: " PULL_SMALL
if [[ "$PULL_SMALL" =~ ^[Yy]$ ]]; then
    echo -e "${CYAN}→${NC} Pulling llama3.2:3b..."
    ollama pull llama3.2:3b
    echo -e "${GREEN}✓${NC} llama3.2:3b downloaded"
fi

# ─── VERIFY ───
echo ""
echo -e "${CYAN}${BOLD}Installed Models:${NC}"
ollama list

echo ""
echo -e "${GREEN}${BOLD}✅ Ollama setup complete!${NC}"
echo ""
echo -e "  Test it: ${CYAN}ollama run llama3.1:8b \"Hello, I am Bruno\"${NC}"
echo ""