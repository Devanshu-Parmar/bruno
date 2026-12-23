"""
BRUNO — Edge TTS Engine
Uses Microsoft Edge's free TTS API. Natural-sounding voices.
Requires internet connection.
"""

import io
import asyncio
import tempfile
import numpy as np
from pathlib import Path
from typing import Optional

from config.logging_config import get_logger

logger = get_logger("tts.edge")


class EdgeTTS:
    """
    Microsoft Edge TTS — free, high-quality, natural voices.
    """

    # Great voice options:
    # en-US-GuyNeural        — Male, natural (RECOMMENDED for JARVIS vibe)
    # en-US-ChristopherNeural — Male, deeper
    # en-US-EricNeural        — Male, calm
    # en-US-JennyNeural       — Female, natural
    # en-GB-RyanNeural        — British male
    
    def __init__(self, voice: str = "en-US-GuyNeural", rate: str = "+10%", volume: str = "+0%"):
        self.voice = voice
        self.rate = rate
        self.volume = volume
        self.output_sample_rate = 24000
        self._initialized = False
        self._engine = "edge"

    def initialize(self):
        """Verify edge-tts is available."""
        try:
            import edge_tts
            self._initialized = True
            logger.info(f"Edge TTS initialized: voice={self.voice}")
        except ImportError:
            raise ImportError("edge-tts not installed. Run: pip install edge-tts")

    def synthesize(self, text: str) -> Optional[np.ndarray]:
        """
        Synthesize text to audio.
        
        Args:
            text: Text to speak
            
        Returns:
            numpy array of audio (float32)
        """
        if not text or not text.strip():
            return None

        try:
            # Run async synthesis in sync context
            loop = None
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                pass

            if loop and loop.is_running():
                # We're inside an async context — use a thread
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(self._synthesize_sync, text)
                    return future.result(timeout=30)
            else:
                return asyncio.run(self._synthesize_async(text))

        except Exception as e:
            logger.error(f"Edge TTS synthesis error: {e}")
            return None

    def _synthesize_sync(self, text: str) -> Optional[np.ndarray]:
        """Run async synthesis from a sync context."""
        return asyncio.run(self._synthesize_async(text))

    async def _synthesize_async(self, text: str) -> Optional[np.ndarray]:
        """Async synthesis using edge-tts."""
        import edge_tts

        try:
            communicate = edge_tts.Communicate(
                text=text,
                voice=self.voice,
                rate=self.rate,
                volume=self.volume,
            )

            # Save to temp file then load
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp_path = tmp.name

            await communicate.save(tmp_path)

            # Load MP3 and convert to numpy
            audio = self._load_audio_file(tmp_path)

            # Cleanup
            Path(tmp_path).unlink(missing_ok=True)

            return audio

        except Exception as e:
            logger.error(f"Edge TTS async error: {e}")
            return None

    def _load_audio_file(self, filepath: str) -> Optional[np.ndarray]:
        """Load an audio file and return as float32 numpy array."""
        try:
            # Try soundfile first
            import soundfile as sf
            audio, sr = sf.read(filepath, dtype="float32")
            self.output_sample_rate = sr
            if len(audio.shape) > 1:
                audio = audio[:, 0]  # Mono
            return audio
        except ImportError:
            pass

        try:
            # Try pydub
            from pydub import AudioSegment
            seg = AudioSegment.from_file(filepath)
            seg = seg.set_channels(1)
            self.output_sample_rate = seg.frame_rate
            samples = np.array(seg.get_array_of_samples(), dtype=np.float32)
            samples = samples / 32768.0
            return samples
        except ImportError:
            pass

        try:
            # Try ffmpeg via subprocess
            import subprocess
            result = subprocess.run(
                [
                    "ffmpeg", "-i", filepath,
                    "-f", "s16le", "-acodec", "pcm_s16le",
                    "-ar", "24000", "-ac", "1", "-"
                ],
                capture_output=True,
                timeout=10,
            )
            if result.returncode == 0:
                audio = np.frombuffer(result.stdout, dtype=np.int16).astype(np.float32) / 32768.0
                self.output_sample_rate = 24000
                return audio
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        logger.error("No audio decoder available. Install: pip install soundfile")
        return None

    def unload(self):
        """Cleanup."""
        self._initialized = False

    def get_status(self):
        return {
            "engine": "edge",
            "voice": self.voice,
            "initialized": self._initialized,
        }