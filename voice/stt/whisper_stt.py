"""
BRUNO — Faster-Whisper Speech-to-Text
Primary STT engine using faster-whisper (CTranslate2 optimized Whisper).
Fully offline, high accuracy.
"""

import time
import numpy as np
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.stt.whisper")


class WhisperSTT:
    """
    Faster-Whisper based speech-to-text engine.

    Features:
    - Offline operation
    - Multiple model sizes (tiny → large-v3)
    - CTranslate2 optimized (faster than original Whisper)
    - Language detection
    - Confidence scores
    - CPU and GPU support
    """

    def __init__(
        self,
        model_size: Optional[str] = None,
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
        language: Optional[str] = None,
    ):
        self.model_size = model_size or settings.voice.stt.whisper_model_size
        self.device = device or settings.voice.stt.whisper_device
        self.compute_type = compute_type or settings.voice.stt.whisper_compute_type
        self.language = language or settings.voice.stt.language

        self._model = None
        self._initialized = False

        logger.info(
            f"WhisperSTT created: model={self.model_size}, "
            f"device={self.device}, compute={self.compute_type}"
        )

    def initialize(self):
        """Load the Whisper model."""
        if self._initialized:
            return

        start = time.time()
        logger.info(f"Loading Whisper model '{self.model_size}'...")

        try:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )

            elapsed = time.time() - start
            self._initialized = True
            logger.info(f"Whisper model loaded in {elapsed:.1f}s")

        except ImportError:
            raise ImportError(
                "faster-whisper not installed. "
                "Install with: pip install faster-whisper"
            )
        except Exception as e:
            logger.error(f"Whisper model load failed: {e}")
            raise

    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: Optional[str] = None,
        beam_size: int = 5,
        best_of: int = 1,
        temperature: float = 0.0,
        initial_prompt: Optional[str] = None,
        suppress_blank: bool = True,
    ) -> Dict[str, Any]:
        """
        Transcribe audio to text.

        Args:
            audio: numpy array of audio data (float32, mono)
            sample_rate: Sample rate (should be 16000)
            language: Language code (None for auto-detect)
            beam_size: Beam search size
            best_of: Number of candidates
            temperature: Sampling temperature (0 = greedy)
            initial_prompt: Context prompt
            suppress_blank: Suppress blank outputs

        Returns:
            {
                "text": str,
                "language": str,
                "language_probability": float,
                "segments": [...],
                "duration": float,
                "processing_time": float
            }
        """
        if not self._initialized:
            self.initialize()

        start = time.time()

        # Ensure float32
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        # Normalize if needed
        if audio.max() > 1.0:
            audio = audio / 32768.0

        # Ensure mono
        if len(audio.shape) > 1:
            audio = audio.mean(axis=1)

        try:
            segments, info = self._model.transcribe(
                audio,
                language=language or self.language,
                beam_size=beam_size,
                best_of=best_of,
                temperature=temperature,
                initial_prompt=initial_prompt,
                vad_filter=True,
                vad_parameters=dict(
                    min_silence_duration_ms=500,
                    speech_pad_ms=200,
                ),
                suppress_blank=suppress_blank,
            )

            # Collect segments
            all_segments = []
            full_text_parts = []

            for segment in segments:
                seg_data = {
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text.strip(),
                    "avg_logprob": segment.avg_logprob,
                    "no_speech_prob": segment.no_speech_prob,
                }
                all_segments.append(seg_data)
                if segment.text.strip():
                    full_text_parts.append(segment.text.strip())

            full_text = " ".join(full_text_parts)

            processing_time = time.time() - start
            audio_duration = len(audio) / sample_rate

            result = {
                "text": full_text,
                "language": info.language,
                "language_probability": info.language_probability,
                "segments": all_segments,
                "duration": audio_duration,
                "processing_time": processing_time,
                "rtf": processing_time / audio_duration if audio_duration > 0 else 0,
            }

            logger.debug(
                f"Transcribed: '{full_text[:80]}' "
                f"({processing_time:.2f}s, RTF={result['rtf']:.2f})"
            )

            return result

        except Exception as e:
            logger.error(f"Transcription error: {e}")
            return {
                "text": "",
                "language": self.language,
                "language_probability": 0.0,
                "segments": [],
                "duration": 0.0,
                "processing_time": time.time() - start,
                "error": str(e),
            }

    def transcribe_simple(
        self, audio: np.ndarray, sample_rate: int = 16000
    ) -> str:
        """
        Simple transcription — returns just the text.

        Args:
            audio: Audio data (float32 or int16)
            sample_rate: Sample rate

        Returns:
            Transcribed text string
        """
        result = self.transcribe(audio, sample_rate)
        return result["text"]

    def is_available(self) -> bool:
        """Check if faster-whisper is available."""
        try:
            import faster_whisper
            return True
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": "faster-whisper",
            "model": self.model_size,
            "device": self.device,
            "compute_type": self.compute_type,
            "initialized": self._initialized,
            "language": self.language,
        }

    def unload(self):
        """Unload model from memory."""
        if self._model:
            del self._model
            self._model = None
            self._initialized = False
            logger.info("Whisper model unloaded")