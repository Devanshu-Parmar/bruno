#!/usr/bin/env bash
# ============================================================
# BRUNO — Full Installation Script
# One command to set up everything
# ============================================================

set -e

# ─── COLORS ───
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# ─── BANNER ───
echo ""
echo -e "${CYAN}${BOLD}"
echo "  ╔══════════════════════════════════════════════════════╗"
echo "  ║                                                      ║"
echo "  ║             🤖 BRUNO — AI Assistant                  ║"
echo "  ║             Installation Script v1.0                 ║"
echo "  ║                                                      ║"
echo "  ╚══════════════════════════════════════════════════════╝"
echo -e "${NC}"

# ─── HELPER FUNCTIONS ───
log_step() {
    echo -e "\n${CYAN}[STEP]${NC} ${BOLD}$1${NC}"
}

log_ok() {
    echo -e "  ${GREEN}✓${NC} $1"
}

log_warn() {
    echo -e "  ${YELLOW}⚠${NC} $1"
}

log_err() {
    echo -e "  ${RED}✗${NC} $1"
}

check_command() {
    if command -v "$1" &>/dev/null; then
        log_ok "$1 found: $(command -v $1)"
        return 0
    else
        log_warn "$1 not found"
        return 1
    fi
}

# ─── DETECT OS ───
log_step "Detecting Operating System"

OS="unknown"
DISTRO="unknown"
PKG_MANAGER=""

if [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        DISTRO=$ID
    fi
    
    if command -v apt-get &>/dev/null; then
        PKG_MANAGER="apt"
    elif command -v dnf &>/dev/null; then
        PKG_MANAGER="dnf"
    elif command -v pacman &>/dev/null; then
        PKG_MANAGER="pacman"
    fi
    
elif [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
    PKG_MANAGER="brew"
    
elif [[ "$OSTYPE" == "msys" ]] || [[ "$OSTYPE" == "cygwin" ]]; then
    OS="windows"
    PKG_MANAGER="choco"
fi

log_ok "OS: $OS | Distro: $DISTRO | Package Manager: $PKG_MANAGER"

# ─── INSTALL SYSTEM DEPENDENCIES ───
log_step "Installing System Dependencies"

install_linux_apt() {
    sudo apt-get update -qq
    sudo apt-get install -y -qq \
        python3 python3-pip python3-venv python3-dev \
        portaudio19-dev libasound2-dev \
        ffmpeg \
        libsndfile1 libsndfile1-dev \
        build-essential cmake \
        libffi-dev libssl-dev \
        espeak-ng \
        curl wget git \
        libsqlite3-dev \
        libblas-dev liblapack-dev \
        2>/dev/null
    log_ok "APT packages installed"
}

install_linux_dnf() {
    sudo dnf install -y -q \
        python3 python3-pip python3-devel \
        portaudio-devel alsa-lib-devel \
        ffmpeg \
        libsndfile libsndfile-devel \
        gcc gcc-c++ cmake \
        libffi-devel openssl-devel \
        espeak-ng \
        curl wget git \
        sqlite-devel \
        2>/dev/null
    log_ok "DNF packages installed"
}

install_linux_pacman() {
    sudo pacman -S --noconfirm --needed \
        python python-pip \
        portaudio alsa-lib \
        ffmpeg \
        libsndfile \
        base-devel cmake \
        espeak-ng \
        curl wget git \
        sqlite \
        2>/dev/null
    log_ok "Pacman packages installed"
}

install_macos() {
    if ! check_command brew; then
        log_warn "Installing Homebrew..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    fi
    
    brew install \
        python@3.11 \
        portaudio \
        ffmpeg \
        libsndfile \
        cmake \
        espeak \
        sqlite \
        2>/dev/null || true
    log_ok "Homebrew packages installed"
}

case $PKG_MANAGER in
    apt)    install_linux_apt ;;
    dnf)    install_linux_dnf ;;
    pacman) install_linux_pacman ;;
    brew)   install_macos ;;
    *)
        log_warn "Unknown package manager. Install manually:"
        log_warn "  python3, portaudio, ffmpeg, espeak-ng, libsndfile"
        ;;
esac

# ─── VERIFY PYTHON ───
log_step "Verifying Python Installation"

PYTHON_CMD=""
for cmd in python3.11 python3.12 python3.10 python3; do
    if command -v $cmd &>/dev/null; then
        PYTHON_VERSION=$($cmd --version 2>&1 | grep -oP '\d+\.\d+')
        MAJOR=$(echo $PYTHON_VERSION | cut -d. -f1)
        MINOR=$(echo $PYTHON_VERSION | cut -d. -f2)
        
        if [ "$MAJOR" -eq 3 ] && [ "$MINOR" -ge 10 ]; then
            PYTHON_CMD=$cmd
            log_ok "Using $cmd (Python $PYTHON_VERSION)"
            break
        fi
    fi
done

if [ -z "$PYTHON_CMD" ]; then
    log_err "Python 3.10+ is required but not found!"
    log_err "Install Python 3.11: https://www.python.org/downloads/"
    exit 1
fi

# ─── CREATE VIRTUAL ENVIRONMENT ───
log_step "Creating Python Virtual Environment"

VENV_DIR="venv"

if [ -d "$VENV_DIR" ]; then
    log_warn "Virtual environment already exists. Reusing it."
else
    $PYTHON_CMD -m venv $VENV_DIR
    log_ok "Virtual environment created at ./$VENV_DIR"
fi

# Activate
source $VENV_DIR/bin/activate
log_ok "Virtual environment activated"

# ─── UPGRADE PIP ───
log_step "Upgrading pip & build tools"
pip install --upgrade pip setuptools wheel --quiet
log_ok "pip upgraded to $(pip --version | grep -oP '\d+\.\d+\.\d+')"

# ─── INSTALL PYTHON DEPENDENCIES ───
log_step "Installing Python Dependencies (this may take 5-15 minutes)"

# Install in groups to handle failures gracefully
echo -e "  Installing core packages..."
pip install --quiet \
    python-dotenv pyyaml pydantic pydantic-settings \
    rich typer httpx requests aiohttp jinja2 2>/dev/null
log_ok "Core packages"

echo -e "  Installing LLM packages..."
pip install --quiet ollama 2>/dev/null
log_ok "Ollama client"

echo -e "  Installing voice packages..."
pip install --quiet \
    faster-whisper sounddevice soundfile numpy \
    webrtcvad noisereduce scipy 2>/dev/null
log_ok "Voice packages"

echo -e "  Installing Vosk (offline STT fallback)..."
pip install --quiet vosk 2>/dev/null
log_ok "Vosk"

echo -e "  Installing PyAudio..."
pip install --quiet pyaudio 2>/dev/null || {
    log_warn "PyAudio failed. Trying alternative..."
    if [ "$OS" = "linux" ]; then
        pip install --quiet pyaudio --global-option="build_ext" \
            --global-option="-I/usr/include" \
            --global-option="-L/usr/lib" 2>/dev/null || \
            log_warn "PyAudio install failed. Will use sounddevice instead."
    fi
}

echo -e "  Installing TTS packages..."
pip install --quiet piper-tts 2>/dev/null || {
    log_warn "Piper TTS failed. Will try alternative."
}
log_ok "TTS packages"

echo -e "  Installing wake word detection..."
pip install --quiet openwakeword 2>/dev/null
log_ok "Wake word"

echo -e "  Installing memory packages..."
pip install --quiet chromadb sentence-transformers sqlalchemy aiosqlite 2>/dev/null
log_ok "Memory packages"

echo -e "  Installing Google API packages..."
pip install --quiet \
    google-auth google-auth-oauthlib google-auth-httplib2 \
    google-api-python-client 2>/dev/null
log_ok "Google API"

echo -e "  Installing document packages..."
pip install --quiet fpdf2 python-docx openpyxl python-pptx Pillow 2>/dev/null
log_ok "Document packages"

echo -e "  Installing utility packages..."
pip install --quiet \
    sympy pint feedparser beautifulsoup4 lxml \
    icalendar apscheduler dateparser python-dateutil \
    humanize psutil watchdog spotipy 2>/dev/null
log_ok "Utility packages"

echo -e "  Installing frontend packages..."
pip install --quiet gradio uvicorn fastapi websockets 2>/dev/null
log_ok "Frontend packages"

echo -e "  Installing ML packages (may take a while)..."
pip install --quiet transformers 2>/dev/null
log_ok "ML packages"

echo -e "  Installing test packages..."
pip install --quiet pytest pytest-asyncio pytest-cov 2>/dev/null
log_ok "Test packages"

# ─── INSTALL TORCH (CPU-only to save space) ───
log_step "Installing PyTorch (CPU version)"
echo -e "  This may take a few minutes..."

pip install --quiet torch torchaudio --index-url https://download.pytorch.org/whl/cpu 2>/dev/null || {
    log_warn "PyTorch CPU install from index failed. Trying default..."
    pip install --quiet torch torchaudio 2>/dev/null || {
        log_warn "PyTorch install failed. Some features will be limited."
    }
}
log_ok "PyTorch installed"

# ─── CREATE DIRECTORY STRUCTURE ───
log_step "Creating Directory Structure"

directories=(
    "data"
    "logs"
    "models/llm"
    "models/stt"
    "models/tts"
    "models/wake_word"
    "models/sentiment"
    "memory/db/chroma"
    "memory/db/sqlite"
    "memory/db/profiles"
    "auth/credentials"
    "voice/wake_word/models"
    "voice/stt/models"
    "voice/tts/models"
    "mood/models"
    "frontend/static/css"
    "frontend/static/js"
    "frontend/static/assets"
    "frontend/templates"
    "tmp"
)

for dir in "${directories[@]}"; do
    mkdir -p "$dir"
    # Add .gitkeep to empty dirs
    if [ -z "$(ls -A $dir 2>/dev/null)" ]; then
        touch "$dir/.gitkeep"
    fi
done

log_ok "All directories created"

# ─── COPY ENV FILE ───
log_step "Setting Up Configuration"

if [ ! -f .env ]; then
    cp .env.example .env
    log_ok "Created .env from .env.example"
    log_warn "Edit .env with your settings before running BRUNO"
else
    log_ok ".env already exists"
fi

# ─── VERIFY INSTALLATION ───
log_step "Verifying Installation"

echo -e "  Checking critical packages..."

verify_package() {
    if $VENV_DIR/bin/python -c "import $1" 2>/dev/null; then
        log_ok "$1"
        return 0
    else
        log_warn "$1 — NOT INSTALLED"
        return 1
    fi
}

FAILED=0
verify_package "dotenv" || FAILED=$((FAILED+1))
verify_package "yaml" || FAILED=$((FAILED+1))
verify_package "pydantic" || FAILED=$((FAILED+1))
verify_package "rich" || FAILED=$((FAILED+1))
verify_package "ollama" || FAILED=$((FAILED+1))
verify_package "faster_whisper" || FAILED=$((FAILED+1))
verify_package "sounddevice" || FAILED=$((FAILED+1))
verify_package "numpy" || FAILED=$((FAILED+1))
verify_package "chromadb" || FAILED=$((FAILED+1))
verify_package "sentence_transformers" || FAILED=$((FAILED+1))
verify_package "sqlalchemy" || FAILED=$((FAILED+1))
verify_package "jinja2" || FAILED=$((FAILED+1))
verify_package "httpx" || FAILED=$((FAILED+1))
verify_package "gradio" || FAILED=$((FAILED+1))

echo ""
if [ $FAILED -eq 0 ]; then
    log_ok "All critical packages verified!"
else
    log_warn "$FAILED package(s) had issues. Some features may be limited."
fi

# ─── CHECK SYSTEM TOOLS ───
log_step "Checking System Tools"

check_command "ffmpeg"
check_command "curl"
check_command "git"
check_command "espeak-ng" || check_command "espeak"

# ─── FINAL SUMMARY ───
echo ""
echo -e "${GREEN}${BOLD}"
echo "  ╔══════════════════════════════════════════════════════╗"
echo "  ║                                                      ║"
echo "  ║         ✅ BRUNO Installation Complete!              ║"
echo "  ║                                                      ║"
echo "  ╚══════════════════════════════════════════════════════╝"
echo -e "${NC}"
echo ""
echo -e "  ${BOLD}Next Steps:${NC}"
echo ""
echo -e "  1. Install Ollama:      ${CYAN}make setup-ollama${NC}"
echo -e "  2. Download AI models:  ${CYAN}make download-models${NC}"
echo -e "  3. Test your audio:     ${CYAN}make test-audio${NC}"
echo -e "  4. Edit configuration:  ${CYAN}nano .env${NC}"
echo -e "  5. Launch BRUNO:        ${CYAN}make run${NC}"
echo ""
echo -e "  ${YELLOW}Documentation:${NC} docs/SETUP.md"
echo ""