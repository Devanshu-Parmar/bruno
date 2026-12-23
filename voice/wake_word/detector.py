"""
BRUNO — Wake Word Detector
Listens for "Bruno" (or "Hey Bruno") using OpenWakeWord.
Falls back to keyword spotting if OpenWakeWord unavailable.
"""

import time
import numpy as np
from typing import Optional, Callable
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.wake_word")


class WakeWordDetector:
    """
    Detects the wake word "Bruno" / "Hey Bruno" in audio streams.

    Primary: OpenWakeWord (neural network based)
    Fallback: Keyword detection via STT text matching
    """

    def __init__(
        self,
        phrase: Optional[str] = None,
        threshold: Optional[float] = None,
        cooldown_seconds: float = 2.0,
    ):
        self.phrase = phrase or settings.voice.wake_word.phrase
        self.threshold = threshold or settings.voice.wake_word.threshold
        self.cooldown_seconds = cooldown_seconds

        self._model = None
        self._engine: str = "none"
        self._initialized = False
        self._last_detection_time: float = 0
        self._callback: Optional[Callable] = None

        logger.info(
            f"WakeWordDetector created: phrase='{self.phrase}', "
            f"threshold={self.threshold}"
        )

    def initialize(self):
        """Initialize the wake word detection model."""
        if self._initialized:
            return

        # ─── TRY OPENWAKEWORD ───
        try:
            self._init_openwakeword()
            return
        except ImportError:
            logger.warning("OpenWakeWord not installed")
        except Exception as e:
            logger.warning(f"OpenWakeWord init failed: {e}")

        # ─── FALLBACK: keyword detection via STT ───
        logger.info(
            "Using keyword-based wake word detection. "
            "Audio will be transcribed and checked for 'bruno'."
        )
        self._engine = "keyword"
        self._initialized = True

    def _init_openwakeword(self):
        """Initialize OpenWakeWord engine."""
        import openwakeword
        from openwakeword.model import Model

        # Download default models if needed
        try:
            openwakeword.utils.download_models()
        except Exception as e:
            logger.warning(f"Model download skipped: {e}")

        # Find best matching model
        model_name = self._resolve_model_name()

        self._model = Model(
            wakeword_models=[model_name] if model_name else None,
            inference_framework="onnx",
        )

        self._engine = "openwakeword"
        self._initialized = True
        logger.info(f"OpenWakeWord initialized: model={model_name or 'default'}")

    def _resolve_model_name(self) -> Optional[str]:
        """Find the best wake word model."""
        phrase = self.phrase.lower().replace(" ", "_")

        builtin_models = {
            "hey_bruno": "hey_jarvis",  # Closest match
            "bruno": "hey_jarvis",
            "hey_jarvis": "hey_jarvis",
            "alexa": "alexa",
            "hey_mycroft": "hey_mycroft",
        }

        if phrase in builtin_models:
            model = builtin_models[phrase]
            if phrase in ("hey_bruno", "bruno"):
                logger.info(
                    f"No exact model for '{phrase}', "
                    f"using '{model}' as proxy."
                )
            return model

        # Check for custom model files
        custom_dir = Path(settings.project_root) / "voice" / "wake_word" / "models"
        for ext in [".tflite", ".onnx"]:
            custom_path = custom_dir / f"{phrase}{ext}"
            if custom_path.exists():
                logger.info(f"Custom wake word model: {custom_path}")
                return str(custom_path)

        return "hey_jarvis"

    def detect(self, audio_chunk: np.ndarray) -> bool:
        """
        Check if wake word is in audio chunk.

        Args:
            audio_chunk: float32 or int16, 16kHz mono

        Returns:
            True if detected (respecting cooldown)
        """
        if not self._initialized:
            self.initialize()

        # Cooldown check
        now = time.time()
        if now - self._last_detection_time < self.cooldown_seconds:
            return False

        if self._engine == "openwakeword":
            return self._detect_openwakeword(audio_chunk)

        # Keyword engine doesn't process audio — uses text
        return False

    def _detect_openwakeword(self, audio_chunk: np.ndarray) -> bool:
        """Detect using OpenWakeWord neural model."""
        try:
            # Convert to int16
            if audio_chunk.dtype == np.float32:
                audio_int16 = (audio_chunk * 32767).astype(np.int16)
            else:
                audio_int16 = audio_chunk.astype(np.int16)

            prediction = self._model.predict(audio_int16)

            for model_name, scores in prediction.items():
                if isinstance(scores, (list, np.ndarray)):
                    score = max(scores) if len(scores) > 0 else 0
                else:
                    score = float(scores)

                if score >= self.threshold:
                    self._last_detection_time = time.time()
                    logger.info(
                        f"Wake word! model={model_name}, score={score:.3f}"
                    )
                    self._model.reset()

                    if self._callback:
                        self._callback()

                    return True

            return False

        except Exception as e:
            logger.error(f"Wake word detection error: {e}")
            return False

    def detect_in_text(self, text: str) -> bool:
        """
        Detect wake word in transcribed text (fallback method).
        """
        text_lower = text.lower().strip()

        wake_phrases = [
            "hey bruno", "hey, bruno", "hey brno",
            "a bruno", "hey pruno", "hey bro",
            "hey bruno,", "bruno",
        ]

        for phrase in wake_phrases:
            if phrase in text_lower:
                now = time.time()
                if now - self._last_detection_time >= self.cooldown_seconds:
                    self._last_detection_time = now
                    logger.info(f"Wake word in text: '{phrase}'")
                    return True

        return False

    def set_callback(self, callback: Callable):
        self._callback = callback

    def set_threshold(self, threshold: float):
        self.threshold = max(0.0, min(1.0, threshold))

    def reset(self):
        """Reset detection state."""
        if self._model and self._engine == "openwakeword":
            try:
                self._model.reset()
            except Exception:
                pass
        self._last_detection_time = 0

    @property
    def engine(self) -> str:
        return self._engine

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    def get_status(self) -> dict:
        return {
            "engine": self._engine,
            "initialized": self._initialized,
            "phrase": self.phrase,
            "threshold": self.threshold,
        }