"""
BRUNO — Voice Activity Detection & Silence Detection
Detects when the user starts and stops speaking.
Supports webrtcvad (lightweight) and energy-based fallback.
"""

import struct
import time
import collections
from typing import Optional, Tuple

import numpy as np

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.vad")


class SilenceDetector:
    """
    Detects speech vs silence in audio streams.

    Uses a combination of:
    1. WebRTC VAD (if available) — best accuracy
    2. Energy-based detection — fallback

    Manages the state machine:
    IDLE → SPEECH_START → SPEAKING → SPEECH_END → IDLE
    """

    # States
    STATE_IDLE = "idle"
    STATE_SPEECH_START = "speech_start"
    STATE_SPEAKING = "speaking"
    STATE_SPEECH_END = "speech_end"

    def __init__(
        self,
        sample_rate: int = 16000,
        aggressiveness: int = 2,
        silence_timeout_ms: int = 1500,
        speech_pad_ms: int = 300,
        min_speech_ms: int = 250,
        energy_threshold: float = 0.01,
    ):
        self.sample_rate = sample_rate
        self.aggressiveness = aggressiveness
        self.silence_timeout_ms = silence_timeout_ms
        self.speech_pad_ms = speech_pad_ms
        self.min_speech_ms = min_speech_ms
        self.energy_threshold = energy_threshold

        # State
        self._state = self.STATE_IDLE
        self._speech_start_time: Optional[float] = None
        self._last_speech_time: Optional[float] = None

        # Ring buffer for smoothing
        self._ring_buffer_size = 30  # Number of frames to consider
        self._ring_buffer = collections.deque(maxlen=self._ring_buffer_size)
        self._speech_threshold = 0.6  # % of frames with speech to trigger

        # WebRTC VAD
        self._vad = None
        self._use_webrtc = False
        self._init_vad()

        logger.info(
            f"SilenceDetector initialized: "
            f"webrtc={'yes' if self._use_webrtc else 'no'}, "
            f"aggressiveness={aggressiveness}, "
            f"silence_timeout={silence_timeout_ms}ms"
        )

    def _init_vad(self):
        """Initialize WebRTC VAD if available."""
        try:
            import webrtcvad
            self._vad = webrtcvad.Vad(self.aggressiveness)
            self._use_webrtc = True
            logger.info("WebRTC VAD initialized")
        except ImportError:
            logger.warning(
                "webrtcvad not available. Using energy-based detection. "
                "Install with: pip install webrtcvad"
            )
            self._use_webrtc = False
        except Exception as e:
            logger.warning(f"WebRTC VAD init failed: {e}")
            self._use_webrtc = False

    def is_speech(self, audio_chunk: np.ndarray) -> bool:
        """
        Detect if an audio chunk contains speech.

        Args:
            audio_chunk: numpy array of audio samples (float32 or int16)

        Returns:
            True if speech is detected
        """
        if self._use_webrtc:
            return self._webrtc_is_speech(audio_chunk)
        else:
            return self._energy_is_speech(audio_chunk)

    def _webrtc_is_speech(self, audio_chunk: np.ndarray) -> bool:
        """Use WebRTC VAD to detect speech."""
        try:
            # WebRTC VAD needs 16-bit PCM, specific frame sizes
            # Valid frame durations: 10, 20, or 30 ms
            if audio_chunk.dtype == np.float32:
                audio_int16 = (audio_chunk * 32767).astype(np.int16)
            elif audio_chunk.dtype == np.int16:
                audio_int16 = audio_chunk
            else:
                audio_int16 = audio_chunk.astype(np.int16)

            # WebRTC VAD expects specific frame sizes
            frame_duration_ms = 30  # 30ms frames
            frame_size = int(self.sample_rate * frame_duration_ms / 1000)

            # Process available complete frames
            speech_detected = False
            for i in range(0, len(audio_int16) - frame_size + 1, frame_size):
                frame = audio_int16[i: i + frame_size]
                frame_bytes = frame.tobytes()

                try:
                    if self._vad.is_speech(frame_bytes, self.sample_rate):
                        speech_detected = True
                        break
                except Exception:
                    # Frame size mismatch, fall back to energy
                    return self._energy_is_speech(audio_chunk)

            return speech_detected

        except Exception as e:
            logger.debug(f"WebRTC VAD error, falling back to energy: {e}")
            return self._energy_is_speech(audio_chunk)

    def _energy_is_speech(self, audio_chunk: np.ndarray) -> bool:
        """Energy-based speech detection (fallback)."""
        if audio_chunk.dtype != np.float32:
            audio_float = audio_chunk.astype(np.float32) / 32767.0
        else:
            audio_float = audio_chunk

        # RMS energy
        rms = np.sqrt(np.mean(audio_float ** 2))
        return rms > self.energy_threshold

    def process_chunk(
        self, audio_chunk: np.ndarray
    ) -> Tuple[str, bool]:
        """
        Process an audio chunk and return state transitions.

        Args:
            audio_chunk: Audio data

        Returns:
            Tuple of (state, state_changed)
            state: One of STATE_IDLE, STATE_SPEECH_START, STATE_SPEAKING, STATE_SPEECH_END
        """
        now = time.time()
        is_speech = self.is_speech(audio_chunk)

        # Add to ring buffer
        self._ring_buffer.append(is_speech)

        # Calculate speech ratio in ring buffer
        if len(self._ring_buffer) > 0:
            speech_ratio = sum(self._ring_buffer) / len(self._ring_buffer)
        else:
            speech_ratio = 0.0

        old_state = self._state

        # ─── STATE MACHINE ───
        if self._state == self.STATE_IDLE:
            if speech_ratio >= self._speech_threshold:
                self._state = self.STATE_SPEECH_START
                self._speech_start_time = now
                self._last_speech_time = now
                logger.debug("Speech started")

        elif self._state == self.STATE_SPEECH_START:
            self._state = self.STATE_SPEAKING
            if is_speech:
                self._last_speech_time = now

        elif self._state == self.STATE_SPEAKING:
            if is_speech:
                self._last_speech_time = now
            else:
                # Check silence timeout
                silence_duration = (now - self._last_speech_time) * 1000  # ms
                if silence_duration >= self.silence_timeout_ms:
                    # Check minimum speech duration
                    speech_duration = (now - self._speech_start_time) * 1000
                    if speech_duration >= self.min_speech_ms:
                        self._state = self.STATE_SPEECH_END
                        logger.debug(
                            f"Speech ended: duration={speech_duration:.0f}ms"
                        )
                    else:
                        # Too short, ignore
                        self._state = self.STATE_IDLE
                        self._ring_buffer.clear()
                        logger.debug("Speech too short, ignoring")

        elif self._state == self.STATE_SPEECH_END:
            self._state = self.STATE_IDLE
            self._ring_buffer.clear()
            self._speech_start_time = None
            self._last_speech_time = None

        state_changed = old_state != self._state
        return self._state, state_changed

    def reset(self):
        """Reset detector state."""
        self._state = self.STATE_IDLE
        self._speech_start_time = None
        self._last_speech_time = None
        self._ring_buffer.clear()

    @property
    def state(self) -> str:
        return self._state

    @property
    def is_speaking(self) -> bool:
        return self._state in (self.STATE_SPEECH_START, self.STATE_SPEAKING)

    @property
    def speech_duration(self) -> float:
        """Current speech duration in seconds."""
        if self._speech_start_time:
            return time.time() - self._speech_start_time
        return 0.0