"""
BRUNO — Piper Text-to-Speech
Primary TTS engine — fast, natural-sounding, fully offline.
Uses ONNX models for efficient inference.
"""

import io
import time
import wave
import subprocess
import struct
import numpy as np
from typing import Optional, Dict, Any
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.tts.piper")


class PiperTTS:
    """
    Piper TTS engine — fast neural TTS.

    Features:
    - Very fast synthesis (real-time or faster)
    - Natural-sounding voices
    - Fully offline
    - Multiple voices available
    - Low resource usage
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        speaker_id: int = 0,
        speed: float = 1.0,
        output_sample_rate: int = 22050,
    ):
        self.model_path = model_path or settings.voice.tts.piper_model_path
        self.speaker_id = speaker_id
        self.speed = speed or settings.voice.tts.speed
        self.output_sample_rate = output_sample_rate

        self._synthesizer = None
        self._engine: str = "none"
        self._initialized = False

        logger.info(
            f"PiperTTS created: model={self.model_path}, speed={self.speed}"
        )

    def initialize(self):
        """Initialize Piper TTS."""
        if self._initialized:
            return

        start = time.time()

        # ─── TRY PIPER PYTHON LIBRARY ───
        try:
            self._init_piper_python()
            elapsed = time.time() - start
            logger.info(f"Piper TTS initialized (python) in {elapsed:.1f}s")
            return
        except ImportError:
            logger.info("piper-tts python package not available")
        except Exception as e:
            logger.warning(f"Piper python init failed: {e}")

        # ─── TRY PIPER CLI ───
        try:
            self._init_piper_cli()
            elapsed = time.time() - start
            logger.info(f"Piper TTS initialized (CLI) in {elapsed:.1f}s")
            return
        except Exception as e:
            logger.warning(f"Piper CLI not available: {e}")

        # ─── FALLBACK TO ESPEAK ───
        try:
            self._init_espeak()
            elapsed = time.time() - start
            logger.info(f"eSpeak TTS initialized in {elapsed:.1f}s")
            return
        except Exception as e:
            logger.warning(f"eSpeak not available: {e}")

        logger.error("No TTS engine available!")
        self._engine = "none"
        self._initialized = True  # Mark as initialized to prevent retries

    def _init_piper_python(self):
        """Initialize using piper-tts Python package."""
        from piper import PiperVoice

        model_file = Path(self.model_path)
        if not model_file.exists():
            raise FileNotFoundError(f"Piper model not found: {self.model_path}")

        config_file = Path(f"{self.model_path}.json")

        self._synthesizer = PiperVoice.load(
            str(model_file),
            config_path=str(config_file) if config_file.exists() else None,
        )
        self._engine = "piper_python"
        self._initialized = True

    def _init_piper_cli(self):
        """Initialize using Piper CLI binary."""
        # Check if piper CLI is available
        result = subprocess.run(
            ["piper", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode != 0:
            raise RuntimeError("Piper CLI not found")

        model_file = Path(self.model_path)
        if not model_file.exists():
            raise FileNotFoundError(f"Piper model not found: {self.model_path}")

        self._engine = "piper_cli"
        self._initialized = True

    def _init_espeak(self):
        """Initialize eSpeak as fallback."""
        for cmd in ["espeak-ng", "espeak"]:
            try:
                result = subprocess.run(
                    [cmd, "--version"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if result.returncode == 0:
                    self._synthesizer = cmd
                    self._engine = "espeak"
                    self._initialized = True
                    return
            except FileNotFoundError:
                continue

        raise RuntimeError("eSpeak not found")

    def synthesize(self, text: str) -> Optional[np.ndarray]:
        """
        Convert text to audio.

        Args:
            text: Text to speak

        Returns:
            numpy array of audio samples (float32) or None on failure
        """
        if not self._initialized:
            self.initialize()

        if not text or not text.strip():
            return None

        start = time.time()

        try:
            if self._engine == "piper_python":
                audio = self._synthesize_piper_python(text)
            elif self._engine == "piper_cli":
                audio = self._synthesize_piper_cli(text)
            elif self._engine == "espeak":
                audio = self._synthesize_espeak(text)
            else:
                logger.error("No TTS engine available")
                return None

            if audio is not None:
                elapsed = time.time() - start
                duration = len(audio) / self.output_sample_rate
                logger.debug(
                    f"Synthesized: {len(text)} chars → "
                    f"{duration:.1f}s audio in {elapsed:.2f}s"
                )

            return audio

        except Exception as e:
            logger.error(f"TTS synthesis error: {e}")
            return None

    def _synthesize_piper_python(self, text: str) -> Optional[np.ndarray]:
        """Synthesize using Piper Python library."""
        audio_buffer = io.BytesIO()

        with wave.open(audio_buffer, "wb") as wav_file:
            self._synthesizer.synthesize(
                text,
                wav_file,
                speaker_id=self.speaker_id,
                length_scale=1.0 / self.speed if self.speed > 0 else 1.0,
            )

        audio_buffer.seek(0)

        with wave.open(audio_buffer, "rb") as wav_file:
            n_frames = wav_file.getnframes()
            self.output_sample_rate = wav_file.getframerate()
            sample_width = wav_file.getsampwidth()
            raw_data = wav_file.readframes(n_frames)

        # Convert bytes to numpy array
        if sample_width == 2:  # 16-bit
            audio = np.frombuffer(raw_data, dtype=np.int16).astype(np.float32) / 32768.0
        elif sample_width == 4:  # 32-bit
            audio = np.frombuffer(raw_data, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            audio = np.frombuffer(raw_data, dtype=np.int16).astype(np.float32) / 32768.0

        return audio

    def _synthesize_piper_cli(self, text: str) -> Optional[np.ndarray]:
        """Synthesize using Piper CLI."""
        try:
            cmd = [
                "piper",
                "--model", self.model_path,
                "--output-raw",
                "--length-scale", str(1.0 / self.speed if self.speed > 0 else 1.0),
            ]

            result = subprocess.run(
                cmd,
                input=text,
                capture_output=True,
                text=False,
                timeout=30,
            )

            if result.returncode == 0 and result.stdout:
                audio = np.frombuffer(
                    result.stdout, dtype=np.int16
                ).astype(np.float32) / 32768.0
                return audio

        except subprocess.TimeoutExpired:
            logger.error("Piper CLI timed out")
        except Exception as e:
            logger.error(f"Piper CLI error: {e}")

        return None

    def _synthesize_espeak(self, text: str) -> Optional[np.ndarray]:
        """Synthesize using eSpeak (fallback)."""
        try:
            cmd = [
                self._synthesizer,  # "espeak-ng" or "espeak"
                "--stdout",
                "-v", "en",
                "-s", str(int(175 * self.speed)),  # Speed in words per minute
                text,
            ]

            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=15,
            )

            if result.returncode == 0 and result.stdout:
                # Parse WAV output
                wav_buffer = io.BytesIO(result.stdout)
                with wave.open(wav_buffer, "rb") as wav_file:
                    self.output_sample_rate = wav_file.getframerate()
                    n_frames = wav_file.getnframes()
                    raw_data = wav_file.readframes(n_frames)

                audio = np.frombuffer(
                    raw_data, dtype=np.int16
                ).astype(np.float32) / 32768.0
                return audio

        except Exception as e:
            logger.error(f"eSpeak error: {e}")

        return None

    def synthesize_to_file(self, text: str, output_path: str) -> bool:
        """Synthesize text and save to WAV file."""
        audio = self.synthesize(text)
        if audio is None:
            return False

        try:
            import soundfile as sf
            sf.write(output_path, audio, self.output_sample_rate)
            return True
        except ImportError:
            # Fallback: use wave module
            try:
                audio_int16 = (audio * 32767).astype(np.int16)
                with wave.open(output_path, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(self.output_sample_rate)
                    wf.writeframes(audio_int16.tobytes())
                return True
            except Exception as e:
                logger.error(f"Save to file error: {e}")
                return False

    def is_available(self) -> bool:
        """Check if any TTS engine is available."""
        try:
            import piper
            return True
        except ImportError:
            pass

        for cmd in ["piper", "espeak-ng", "espeak"]:
            try:
                subprocess.run(
                    [cmd, "--version"],
                    capture_output=True,
                    timeout=3,
                )
                return True
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue

        return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "engine": self._engine,
            "model_path": self.model_path,
            "initialized": self._initialized,
            "speed": self.speed,
            "sample_rate": self.output_sample_rate,
        }

    def unload(self):
        """Unload TTS model."""
        self._synthesizer = None
        self._initialized = False
        logger.info("TTS model unloaded")