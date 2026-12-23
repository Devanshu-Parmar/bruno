"""
BRUNO — Vosk Speech-to-Text
Fallback STT engine — ultra-lightweight, fully offline.
Lower accuracy than Whisper but much faster and smaller.
"""

import json
import time
import numpy as np
from typing import Optional, Dict, Any
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.stt.vosk")


class VoskSTT:
    """
    Vosk-based speech-to-text engine.

    Features:
    - Very lightweight (~40MB model)
    - Fast startup
    - Low CPU usage
    - Streaming support
    - Fully offline
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        sample_rate: int = 16000,
    ):
        self.model_path = model_path or settings.voice.stt.vosk_model_path
        self.sample_rate = sample_rate

        self._model = None
        self._recognizer = None
        self._initialized = False

        logger.info(f"VoskSTT created: model_path={self.model_path}")

    def initialize(self):
        """Load the Vosk model."""
        if self._initialized:
            return

        start = time.time()

        try:
            from vosk import Model, KaldiRecognizer, SetLogLevel

            # Suppress Vosk's verbose logging
            SetLogLevel(-1)

            model_dir = Path(self.model_path)
            if not model_dir.exists():
                raise FileNotFoundError(
                    f"Vosk model not found at: {self.model_path}\n"
                    f"Download with: make download-models"
                )

            self._model = Model(str(model_dir))
            self._recognizer = KaldiRecognizer(
                self._model, self.sample_rate
            )
            self._recognizer.SetWords(True)

            elapsed = time.time() - start
            self._initialized = True
            logger.info(f"Vosk model loaded in {elapsed:.1f}s")

        except ImportError:
            raise ImportError(
                "vosk not installed. Install with: pip install vosk"
            )
        except Exception as e:
            logger.error(f"Vosk model load failed: {e}")
            raise

    def transcribe(
        self, audio: np.ndarray, sample_rate: int = 16000
    ) -> Dict[str, Any]:
        """
        Transcribe audio to text.

        Args:
            audio: numpy array (float32 or int16)
            sample_rate: Sample rate (must be 16000 for most Vosk models)

        Returns:
            {"text": str, "confidence": float, "words": [...]}
        """
        if not self._initialized:
            self.initialize()

        start = time.time()

        # Convert to int16 bytes (Vosk expects raw PCM bytes)
        if audio.dtype == np.float32:
            audio_int16 = (audio * 32767).astype(np.int16)
        elif audio.dtype == np.int16:
            audio_int16 = audio
        else:
            audio_int16 = audio.astype(np.int16)

        audio_bytes = audio_int16.tobytes()

        try:
            # Reset recognizer for fresh transcription
            from vosk import KaldiRecognizer
            self._recognizer = KaldiRecognizer(
                self._model, self.sample_rate
            )
            self._recognizer.SetWords(True)

            # Feed audio in chunks
            chunk_size = 4000  # bytes
            for i in range(0, len(audio_bytes), chunk_size):
                chunk = audio_bytes[i: i + chunk_size]
                self._recognizer.AcceptWaveform(chunk)

            # Get final result
            result_json = self._recognizer.FinalResult()
            result = json.loads(result_json)

            text = result.get("text", "").strip()
            words = result.get("result", [])

            # Calculate average confidence
            confidence = 0.0
            if words:
                confidence = sum(
                    w.get("conf", 0) for w in words
                ) / len(words)

            processing_time = time.time() - start

            logger.debug(
                f"Vosk transcribed: '{text[:80]}' "
                f"(conf={confidence:.2f}, {processing_time:.2f}s)"
            )

            return {
                "text": text,
                "confidence": confidence,
                "words": words,
                "processing_time": processing_time,
            }

        except Exception as e:
            logger.error(f"Vosk transcription error: {e}")
            return {
                "text": "",
                "confidence": 0.0,
                "words": [],
                "processing_time": time.time() - start,
                "error": str(e),
            }

    def transcribe_simple(
        self, audio: np.ndarray, sample_rate: int = 16000
    ) -> str:
        """Simple transcription — returns just the text."""
        result = self.transcribe(audio, sample_rate)
        return result["text"]

    def transcribe_stream(self, audio_chunk: np.ndarray) -> Optional[str]:
        """
        Feed a streaming audio chunk. Returns partial result or None.
        For real-time streaming transcription.
        """
        if not self._initialized:
            self.initialize()

        if audio_chunk.dtype == np.float32:
            audio_int16 = (audio_chunk * 32767).astype(np.int16)
        else:
            audio_int16 = audio_chunk.astype(np.int16)

        audio_bytes = audio_int16.tobytes()

        try:
            if self._recognizer.AcceptWaveform(audio_bytes):
                result = json.loads(self._recognizer.Result())
                text = result.get("text", "").strip()
                if text:
                    return text
            else:
                partial = json.loads(self._recognizer.PartialResult())
                return None  # Only return complete results
        except Exception as e:
            logger.error(f"Vosk stream error: {e}")

        return None

    def is_available(self) -> bool:
        """Check if Vosk is available."""
        try:
            import vosk
            return Path(self.model_path).exists()
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "vosk",
            "model_path": self.model_path,
            "initialized": self._initialized,
            "model_exists": Path(self.model_path).exists(),
        }

    def unload(self):
        """Unload model."""
        self._model = None
        self._recognizer = None
        self._initialized = False
        logger.info("Vosk model unloaded")