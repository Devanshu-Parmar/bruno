#!/usr/bin/env bash
# ============================================================
# BRUNO — Launch Script
# ============================================================

set -e

CYAN='\033[0;36m'
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[0;33m'
BOLD='\033[1m'
NC='\033[0m'

VENV_DIR="venv"

# ─── BANNER ───
echo ""
echo -e "${CYAN}${BOLD}"
cat << 'EOF'
    ____  ____  __  ___   ______
   / __ )/ __ \/ / / / | / / __ \
  / __  / /_/ / / / /  |/ / / / /
 / /_/ / _, _/ /_/ / /|  / /_/ /
/_____/_/ |_|\____/_/ |_/\____/

     Your Personal AI Assistant
EOF
echo -e "${NC}"

# ─── CHECK VENV ───
if [ ! -d "$VENV_DIR" ]; then
    echo -e "${RED}[ERROR]${NC} Virtual environment not found!"
    echo -e "  Run: ${CYAN}make install${NC}"
    exit 1
fi

# ─── ACTIVATE ───
source $VENV_DIR/bin/activate

# ─── CHECK OLLAMA ───
if ! command -v ollama &>/dev/null; then
    echo -e "${YELLOW}[WARN]${NC} Ollama not installed. LLM features won't work."
    echo -e "  Run: ${CYAN}make setup-ollama${NC}"
fi

# Check if Ollama is running
if command -v ollama &>/dev/null; then
    if ! curl -s http://localhost:11434/api/tags &>/dev/null; then
        echo -e "${YELLOW}[WARN]${NC} Ollama not running. Starting it..."
        ollama serve &>/dev/null &
        sleep 3
        
        if curl -s http://localhost:11434/api/tags &>/dev/null; then
            echo -e "${GREEN}[OK]${NC} Ollama started"
        else
            echo -e "${YELLOW}[WARN]${NC} Could not start Ollama automatically"
        fi
    else
        echo -e "${GREEN}[OK]${NC} Ollama is running"
    fi
fi

# ─── CHECK ENV ───
if [ ! -f .env ]; then
    echo -e "${YELLOW}[WARN]${NC} No .env file found. Using defaults."
    cp .env.example .env 2>/dev/null || true
fi

# ─── DETERMINE MODE ───
MODE=${1:-voice}

echo -e "${CYAN}[BRUNO]${NC} Launching in ${BOLD}${MODE}${NC} mode..."
echo ""

# ─── LAUNCH ───
exec python main.py --mode "$MODE"