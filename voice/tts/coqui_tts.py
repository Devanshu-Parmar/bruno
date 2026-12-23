"""
BRUNO — Coqui TTS (Fallback)
Higher quality TTS but slower. Used when Piper is not available.
"""

import io
import time
import wave
import numpy as np
from typing import Optional, Dict, Any

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.tts.coqui")


class CoquiTTS:
    """
    Coqui TTS engine — high quality neural TTS.

    Features:
    - Very natural voice quality
    - Multiple models and voices
    - Speaker cloning capability
    - Slower than Piper but higher quality
    """

    def __init__(
        self,
        model_name: Optional[str] = None,
        gpu: bool = False,
    ):
        self.model_name = (
            model_name or settings.voice.tts.coqui_model
        )
        self.gpu = gpu

        self._tts = None
        self._initialized = False
        self.output_sample_rate = 22050

        logger.info(f"CoquiTTS created: model={self.model_name}")

    def initialize(self):
        """Load the Coqui TTS model."""
        if self._initialized:
            return

        start = time.time()

        try:
            from TTS.api import TTS

            self._tts = TTS(
                model_name=self.model_name,
                gpu=self.gpu,
            )

            # Get the model's sample rate
            if hasattr(self._tts, "synthesizer") and self._tts.synthesizer:
                config = self._tts.synthesizer.tts_config
                self.output_sample_rate = getattr(
                    config, "audio", {}
                ).get("sample_rate", 22050)

            elapsed = time.time() - start
            self._initialized = True
            logger.info(f"Coqui TTS loaded in {elapsed:.1f}s")

        except ImportError:
            raise ImportError(
                "Coqui TTS not installed. Install with: pip install TTS"
            )
        except Exception as e:
            logger.error(f"Coqui TTS load failed: {e}")
            raise

    def synthesize(self, text: str) -> Optional[np.ndarray]:
        """
        Convert text to audio.

        Args:
            text: Text to synthesize

        Returns:
            numpy array of audio samples (float32)
        """
        if not self._initialized:
            self.initialize()

        if not text or not text.strip():
            return None

        start = time.time()

        try:
            # Coqui TTS returns a list of floats
            wav = self._tts.tts(text=text)

            if wav is not None:
                audio = np.array(wav, dtype=np.float32)

                elapsed = time.time() - start
                duration = len(audio) / self.output_sample_rate
                logger.debug(
                    f"Coqui synthesized: {len(text)} chars → "
                    f"{duration:.1f}s in {elapsed:.2f}s"
                )

                return audio

        except Exception as e:
            logger.error(f"Coqui synthesis error: {e}")

        return None

    def synthesize_to_file(self, text: str, output_path: str) -> bool:
        """Synthesize and save to file."""
        if not self._initialized:
            self.initialize()

        try:
            self._tts.tts_to_file(text=text, file_path=output_path)
            return True
        except Exception as e:
            logger.error(f"Coqui save error: {e}")
            return False

    def list_models(self):
        """List available Coqui TTS models."""
        try:
            from TTS.api import TTS
            return TTS.list_models()
        except Exception:
            return []

    def is_available(self) -> bool:
        """Check if Coqui TTS is available."""
        try:
            from TTS.api import TTS
            return True
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "coqui",
            "model": self.model_name,
            "initialized": self._initialized,
            "gpu": self.gpu,
            "sample_rate": self.output_sample_rate,
        }

    def unload(self):
        """Unload model."""
        self._tts = None
        self._initialized = False
        logger.info("Coqui TTS unloaded")