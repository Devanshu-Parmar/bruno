#!/usr/bin/env bash
# ============================================================
# BRUNO — Download All AI Models
# STT, TTS, Wake Word, Embedding, Sentiment
# ============================================================

set -e

CYAN='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BOLD='\033[1m'
NC='\033[0m'

VENV_DIR="venv"
MODELS_DIR="./models"

echo ""
echo -e "${CYAN}${BOLD}[BRUNO] Downloading AI Models${NC}"
echo ""

# Activate venv
source $VENV_DIR/bin/activate

# ─── 1. FASTER-WHISPER STT MODEL ───
echo -e "${CYAN}[1/5]${NC} Speech-to-Text model (faster-whisper base)..."
python3 -c "
from faster_whisper import WhisperModel
print('  Downloading faster-whisper base model...')
model = WhisperModel('base', device='cpu', compute_type='int8')
print('  ✓ STT model ready')
" 2>/dev/null || {
    echo -e "${YELLOW}  ⚠ faster-whisper download will happen on first run${NC}"
}

# ─── 2. VOSK FALLBACK STT MODEL ───
echo -e "${CYAN}[2/5]${NC} Vosk fallback STT model..."
VOSK_MODEL_DIR="$MODELS_DIR/stt/vosk-model-small-en-us-0.15"
if [ ! -d "$VOSK_MODEL_DIR" ]; then
    echo "  Downloading Vosk small English model (~40MB)..."
    mkdir -p "$MODELS_DIR/stt"
    cd "$MODELS_DIR/stt"
    
    wget -q --show-progress \
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" \
        -O vosk-model.zip 2>/dev/null || \
    curl -L -# \
        "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" \
        -o vosk-model.zip
    
    unzip -q vosk-model.zip
    rm vosk-model.zip
    cd ../../
    echo -e "  ${GREEN}✓${NC} Vosk model downloaded"
else
    echo -e "  ${GREEN}✓${NC} Vosk model already exists"
fi

# ─── 3. PIPER TTS MODEL ───
echo -e "${CYAN}[3/5]${NC} Text-to-Speech model (Piper)..."
PIPER_MODEL_DIR="$MODELS_DIR/tts"
mkdir -p "$PIPER_MODEL_DIR"

PIPER_MODEL_NAME="en_US-lessac-medium"
PIPER_ONNX="$PIPER_MODEL_DIR/${PIPER_MODEL_NAME}.onnx"

if [ ! -f "$PIPER_ONNX" ]; then
    echo "  Downloading Piper voice model (~100MB)..."
    
    PIPER_URL="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/lessac/medium"
    
    wget -q --show-progress \
        "${PIPER_URL}/en_US-lessac-medium.onnx" \
        -O "$PIPER_ONNX" 2>/dev/null || \
    curl -L -# \
        "${PIPER_URL}/en_US-lessac-medium.onnx" \
        -o "$PIPER_ONNX"
    
    wget -q --show-progress \
        "${PIPER_URL}/en_US-lessac-medium.onnx.json" \
        -O "${PIPER_ONNX}.json" 2>/dev/null || \
    curl -L -# \
        "${PIPER_URL}/en_US-lessac-medium.onnx.json" \
        -o "${PIPER_ONNX}.json"
    
    echo -e "  ${GREEN}✓${NC} Piper voice model downloaded"
else
    echo -e "  ${GREEN}✓${NC} Piper model already exists"
fi

# ─── 4. SENTENCE EMBEDDING MODEL ───
echo -e "${CYAN}[4/5]${NC} Sentence embedding model (for memory)..."
python3 -c "
from sentence_transformers import SentenceTransformer
print('  Downloading all-MiniLM-L6-v2 (~80MB)...')
model = SentenceTransformer('all-MiniLM-L6-v2')
print('  ✓ Embedding model ready')
" 2>/dev/null || {
    echo -e "${YELLOW}  ⚠ Embedding model will download on first run${NC}"
}

# ─── 5. OPEN WAKE WORD MODEL ───
echo -e "${CYAN}[5/5]${NC} Wake word detection model..."
python3 -c "
import openwakeword
from openwakeword.model import Model
print('  Downloading wake word models...')
openwakeword.utils.download_models()
print('  ✓ Wake word models ready')
" 2>/dev/null || {
    echo -e "${YELLOW}  ⚠ Wake word models will download on first run${NC}"
}

# ─── SUMMARY ───
echo ""
echo -e "${GREEN}${BOLD}✅ All models downloaded!${NC}"
echo ""
echo "  Models location: $MODELS_DIR/"
echo ""
du -sh $MODELS_DIR/*/ 2>/dev/null || true
echo ""