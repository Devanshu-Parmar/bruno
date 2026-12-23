"""
BRUNO Voice Pipeline v4
=======================
Always-listening with reliable STT-based wake word detection.

SLEEPING:  Energy monitor → STT in thread → check for "bruno"
AWAKE:     VAD waits for speech start (with pre-buffer so first words aren't lost)
RECORDING: Buffer until 2s silence
PROCESSING: STT → Brain
SPEAKING:  TTS playback (interruptible — speak over Bruno to stop him)

Say "Bruno" to wake. Say "sleep" to sleep. Speak during output to interrupt.
"""

import time
import asyncio
import numpy as np
from typing import Optional, Callable, Dict, Any

import sounddevice as sd

from config import settings
from config.logging_config import get_logger
from voice.vad.silence_detector import SilenceDetector
from voice.stt.whisper_stt import WhisperSTT
from voice.tts.piper_tts import PiperTTS

logger = get_logger("voice.pipeline")


class VoicePipeline:

    STATE_SLEEPING = "sleeping"
    STATE_AWAKE = "awake"
    STATE_RECORDING = "recording"
    STATE_PROCESSING = "processing"
    STATE_SPEAKING = "speaking"

    def __init__(self, brain=None):
        self.brain = brain

        # Components
        self.stt: Optional[WhisperSTT] = None
        self.tts = None
        self._cmd_vad: Optional[SilenceDetector] = None

        # State
        self._state = self.STATE_SLEEPING
        self._running = False
        self._loop = None

        # Audio config
        self.sample_rate = 16000
        self.chunk_size = 1024  # ~64ms per chunk
        self.channels = 1
        self.max_recording_seconds = 30

        # ── Wake word detection (energy-based, NO VAD state machine) ──
        self._wake_buffer: list = []
        self._wake_speech_active = False
        self._wake_silence_start: float = 0
        self._wake_checking = False          # True while STT runs
        self._last_wake_check: float = 0

        # Tuned to YOUR mic:  bg_noise_max=0.008, speech_min=0.021
        self._WAKE_ENERGY = 0.01             # Between bg(0.008) and speech(0.021)
        self._WAKE_SILENCE_MS = 700          # 700ms silence = utterance done
        self._WAKE_MIN_CHUNKS = 4            # ~256ms minimum speech
        self._WAKE_MAX_CHUNKS = int(5 * 16000 / 1024)  # 5s safety cap
        self._WAKE_COOLDOWN = 2.0            # Don't re-check within 2s

        # ── Command recording ──
        self._audio_buffer: list = []
        self._pre_buffer: list = []          # Rolling buffer captures speech start
        self._PRE_BUFFER_SIZE = 15           # ~960ms lookback
        self._recording_start_time: float = 0

        # ── Conversation mode ──
        self._conversation_mode = False
        self._last_interaction_time: float = 0
        self._conversation_timeout = 30.0

        # ── Interrupt detection ──
        self._is_playing = False
        self._interrupt_flag = False
        self._interrupt_buffer: list = []
        self._interrupt_frame_count = 0
        self._INTERRUPT_ENERGY = 0.03        # Well above bg, catches speech
        self._INTERRUPT_FRAMES = 5           # ~320ms sustained speech needed

        # ── Callbacks ──
        self._on_wake_word = None
        self._on_transcription = None
        self._on_response = None
        self._on_state_change = None
        self._on_sleep = None

        self._initialized = False

    # ═══════════════════════════════════════════════════════════
    # INITIALIZATION
    # ═══════════════════════════════════════════════════════════

    async def initialize(self):
        if self._initialized:
            return

        start = time.time()
        logger.info("Initializing voice pipeline v4...")

        # Command VAD — very tolerant so it doesn't cut off sentences
        self._cmd_vad = SilenceDetector(
            sample_rate=self.sample_rate,
            aggressiveness=1,           # Least aggressive = most tolerant
            silence_timeout_ms=2000,    # 2 full seconds of silence to stop
            speech_pad_ms=400,          # Pad generously
            min_speech_ms=300,
            energy_threshold=0.005,
        )
        self._cmd_vad._speech_threshold = 0.25  # Only 25% of frames need speech
        logger.info("  OK  Command VAD (tolerant: 2s silence, 25% threshold)")

        # STT
        try:
            self.stt = WhisperSTT()
            self.stt.initialize()
            logger.info(f"  OK  STT (Whisper {self.stt.model_size})")
        except Exception as e:
            logger.error(f"  FAIL STT: {e}")
            try:
                from voice.stt.vosk_stt import VoskSTT
                self.stt = VoskSTT()
                self.stt.initialize()
                logger.info("  OK  STT (Vosk)")
            except Exception:
                self.stt = None

        # TTS
        self.tts = await self._init_tts()

        self._initialized = True
        logger.info(f"Pipeline v4 ready in {time.time() - start:.1f}s")

    async def _init_tts(self):
        """TTS fallback chain: Edge → eSpeak → Piper."""
        try:
            from voice.tts.edge_tts_engine import EdgeTTS
            tts = EdgeTTS(voice="en-US-GuyNeural", rate="+10%")
            tts.initialize()
            logger.info("  OK  TTS (Edge — natural voice)")
            return tts
        except Exception as e:
            logger.info(f"  --  Edge TTS skip: {e}")

        try:
            tts = PiperTTS()
            tts._init_espeak()
            logger.info("  OK  TTS (eSpeak-ng — offline)")
            return tts
        except Exception as e:
            logger.warning(f"  --  eSpeak: {e}")

        try:
            tts = PiperTTS()
            tts.initialize()
            if tts._engine != "none":
                logger.info("  OK  TTS (Piper)")
                return tts
        except Exception:
            pass

        logger.error("  FAIL  No TTS available")
        return None

    # ═══════════════════════════════════════════════════════════
    # MAIN LOOP
    # ═══════════════════════════════════════════════════════════

    async def start(self):
        if not self._initialized:
            await self.initialize()
        if not self.stt:
            logger.error("No STT — cannot start")
            return

        self._running = True
        self._loop = asyncio.get_event_loop()
        self._set_state(self.STATE_SLEEPING)

        print()
        print("=" * 55)
        print("  BRUNO Voice Assistant")
        print("  " + "-" * 51)
        print("  Say 'Bruno' to wake me")
        print("  Say 'sleep' to put me to sleep")
        print("  Talk while I'm speaking to interrupt")
        print("  Ctrl+C to quit")
        print("=" * 55)
        print()
        self._show("Say 'Bruno' to wake me...")

        try:
            def audio_cb(indata, frames, time_info, status):
                if status:
                    logger.debug(f"Audio: {status}")
                chunk = indata[:, 0].copy()
                asyncio.run_coroutine_threadsafe(
                    self._on_audio_chunk(chunk), self._loop
                )

            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                blocksize=self.chunk_size,
                callback=audio_cb,
            ):
                while self._running:
                    await asyncio.sleep(0.1)

                    # Conversation timeout → sleep
                    if (
                        self._state == self.STATE_AWAKE
                        and self._conversation_mode
                        and time.time() - self._last_interaction_time
                        > self._conversation_timeout
                    ):
                        self._go_to_sleep("timeout")

        except KeyboardInterrupt:
            print("\n\n  Goodbye!\n")
        except Exception as e:
            logger.error(f"Pipeline error: {e}", exc_info=True)
        finally:
            self._running = False
            self._set_state(self.STATE_SLEEPING)

    async def stop(self):
        self._running = False

    # ═══════════════════════════════════════════════════════════
    # AUDIO ROUTING (called every ~64ms)
    # ═══════════════════════════════════════════════════════════

    async def _on_audio_chunk(self, chunk: np.ndarray):
        try:
            s = self._state

            # Maintain pre-buffer in non-active states
            if s in (self.STATE_SLEEPING, self.STATE_AWAKE):
                self._pre_buffer.append(chunk.copy())
                if len(self._pre_buffer) > self._PRE_BUFFER_SIZE:
                    self._pre_buffer.pop(0)

            if s == self.STATE_SPEAKING:
                await self._handle_speaking(chunk)
            elif s == self.STATE_SLEEPING:
                await self._handle_sleeping(chunk)
            elif s == self.STATE_AWAKE:
                await self._handle_awake(chunk)
            elif s == self.STATE_RECORDING:
                await self._handle_recording(chunk)
            # PROCESSING: ignore audio

        except Exception as e:
            logger.error(f"Chunk error: {e}")

    # ═══════════════════════════════════════════════════════════
    # SLEEPING — Energy monitor + STT wake word check
    # ═══════════════════════════════════════════════════════════

    async def _handle_sleeping(self, chunk: np.ndarray):
        """
        Simple energy-based detection (NO VAD state machine):
        1. Energy > 0.01 → speech started, buffer audio
        2. Energy < 0.01 for 700ms → speech ended
        3. Run Whisper in thread → check for "bruno"
        """
        if self._wake_checking:
            return  # STT already running

        rms = np.sqrt(np.mean(chunk ** 2))

        if not self._wake_speech_active:
            # ── Waiting for someone to speak ──
            if rms > self._WAKE_ENERGY:
                self._wake_speech_active = True
                self._wake_silence_start = 0
                self._wake_buffer.clear()
                self._wake_buffer.append(chunk.copy())
        else:
            # ── Someone is speaking ──
            self._wake_buffer.append(chunk.copy())

            if rms > self._WAKE_ENERGY:
                # Still speaking — reset silence timer
                self._wake_silence_start = 0
            else:
                # Silence — start or continue counting
                if self._wake_silence_start == 0:
                    self._wake_silence_start = time.time()

                silence_ms = (time.time() - self._wake_silence_start) * 1000

                if silence_ms >= self._WAKE_SILENCE_MS:
                    # Speech ended — count how many chunks had actual speech
                    n_speech = sum(
                        1 for c in self._wake_buffer
                        if np.sqrt(np.mean(c ** 2)) > self._WAKE_ENERGY
                    )

                    if n_speech >= self._WAKE_MIN_CHUNKS:
                        # Enough speech to be a real utterance
                        now = time.time()
                        if now - self._last_wake_check >= self._WAKE_COOLDOWN:
                            self._last_wake_check = now
                            audio = np.concatenate(self._wake_buffer)
                            self._wake_buffer.clear()
                            self._wake_speech_active = False
                            self._wake_silence_start = 0
                            await self._check_wake_word(audio)
                            return

                    # Too short or cooldown — reset
                    self._wake_buffer.clear()
                    self._wake_speech_active = False
                    self._wake_silence_start = 0

            # Safety: cap buffer at 5 seconds
            if len(self._wake_buffer) > self._WAKE_MAX_CHUNKS:
                self._wake_buffer.clear()
                self._wake_speech_active = False
                self._wake_silence_start = 0

    async def _check_wake_word(self, audio: np.ndarray):
        """Run Whisper in thread, check for 'bruno' in text."""
        self._wake_checking = True
        try:
            loop = asyncio.get_event_loop()

            def _transcribe():
                # initial_prompt primes Whisper to recognize "Bruno"
                result = self.stt.transcribe(
                    audio,
                    self.sample_rate,
                    initial_prompt="Hey Bruno",
                    beam_size=3,
                )
                return result.get("text", "")

            text = await loop.run_in_executor(None, _transcribe)

            if not text:
                return

            text = text.strip()
            text_lower = text.lower()
            logger.debug(f"Wake check heard: '{text}'")

            # Check for "bruno" and common Whisper misheard variants
            wake_words = [
                "bruno", "hey bruno", "brno", "pruno",
                "brew no", "bru no", "bronno", "brunno",
                "hey brno", "hey pruno", "runo", "hey runo",
                "bruno,", "hey bruno,", "a bruno",
            ]

            is_wake = any(w in text_lower for w in wake_words)

            if is_wake:
                # Extract any command after the wake word
                command = text_lower
                for w in sorted(wake_words, key=len, reverse=True):
                    command = command.replace(w, "")
                command = command.strip(" ,.:;!?")

                await self._wake_up(command if len(command) > 2 else "")

        except Exception as e:
            logger.error(f"Wake check error: {e}")
        finally:
            self._wake_checking = False

    async def _wake_up(self, immediate_command: str = ""):
        """Transition from sleeping to awake."""
        logger.info(f"WAKE! command='{immediate_command}'")

        if self._on_wake_word:
            self._on_wake_word()

        self._conversation_mode = True
        self._last_interaction_time = time.time()

        if immediate_command:
            # "Bruno what's the weather" → process immediately
            self._show("Got it!")
            await self._play_beep(800, 0.1)
            self._set_state(self.STATE_PROCESSING)
            await self._process_text(immediate_command)
        else:
            # Just "Bruno" → listen for command
            self._show("I'm listening...")
            await self._play_beep(800, 0.12)
            await asyncio.sleep(0.1)
            self._audio_buffer.clear()
            self._pre_buffer.clear()
            self._cmd_vad.reset()
            self._set_state(self.STATE_AWAKE)

    # ═══════════════════════════════════════════════════════════
    # AWAKE — Wait for speech to start
    # ═══════════════════════════════════════════════════════════

    async def _handle_awake(self, chunk: np.ndarray):
        state, changed = self._cmd_vad.process_chunk(chunk)

        if state in (
            SilenceDetector.STATE_SPEECH_START,
            SilenceDetector.STATE_SPEAKING,
        ):
            # Speech detected — start recording
            # Include pre-buffer so first words aren't cut off
            self._audio_buffer.clear()
            self._audio_buffer.extend([c.copy() for c in self._pre_buffer])
            self._audio_buffer.append(chunk.copy())
            self._pre_buffer.clear()
            self._recording_start_time = time.time()
            self._set_state(self.STATE_RECORDING)
            self._show("Listening...")

    # ═══════════════════════════════════════════════════════════
    # RECORDING — Buffer until silence
    # ═══════════════════════════════════════════════════════════

    async def _handle_recording(self, chunk: np.ndarray):
        self._audio_buffer.append(chunk.copy())

        state, changed = self._cmd_vad.process_chunk(chunk)

        if state == SilenceDetector.STATE_SPEECH_END:
            logger.info("Speech ended")
            self._set_state(self.STATE_PROCESSING)
            audio = np.concatenate(self._audio_buffer)
            self._audio_buffer.clear()
            self._cmd_vad.reset()
            asyncio.ensure_future(self._process_speech(audio))
            return

        # Max recording safety
        if time.time() - self._recording_start_time > self.max_recording_seconds:
            logger.warning("Max recording time reached")
            self._set_state(self.STATE_PROCESSING)
            audio = np.concatenate(self._audio_buffer)
            self._audio_buffer.clear()
            self._cmd_vad.reset()
            asyncio.ensure_future(self._process_speech(audio))

    # ═══════════════════════════════════════════════════════════
    # SPEAKING — Interrupt detection
    # ═══════════════════════════════════════════════════════════

    async def _handle_speaking(self, chunk: np.ndarray):
        if not self._is_playing:
            return

        rms = np.sqrt(np.mean(chunk ** 2))

        if rms > self._INTERRUPT_ENERGY:
            self._interrupt_frame_count += 1
            self._interrupt_buffer.append(chunk.copy())

            if self._interrupt_frame_count >= self._INTERRUPT_FRAMES:
                self._interrupt_flag = True
                self._interrupt_frame_count = 0
        else:
            self._interrupt_frame_count = 0
            self._interrupt_buffer.clear()

    # ═══════════════════════════════════════════════════════════
    # PROCESSING — STT → Brain → TTS
    # ═══════════════════════════════════════════════════════════

    async def _process_speech(self, audio: np.ndarray):
        try:
            self._show("Processing...")

            # Run STT in thread (non-blocking)
            loop = asyncio.get_event_loop()
            text = await loop.run_in_executor(
                None, self.stt.transcribe_simple, audio, self.sample_rate
            )

            if not text or not text.strip():
                logger.info("Empty transcription")
                self._return_to_listening()
                return

            text = self._clean_transcript(text.strip())
            await self._process_text(text)

        except Exception as e:
            logger.error(f"Speech error: {e}", exc_info=True)
            self._return_to_listening()

    async def _process_text(self, text: str):
        try:
            logger.info(f"Input: '{text}'")
            print(f"\n  You: {text}")

            if self._on_transcription:
                self._on_transcription(text)

            # ── Check for sleep command ──
            t = text.lower().strip()
            sleep_phrases = [
                "go to sleep", "sleep now", "sleep mode",
                "go sleep", "bruno sleep", "stop listening",
                "good night",
            ]
            if t == "sleep" or any(p in t for p in sleep_phrases):
                print("  Bruno: Going to sleep. Say 'Bruno' when you need me.")
                await self._speak_text(
                    "Going to sleep. Say Bruno when you need me."
                )
                self._go_to_sleep("user command")
                return

            # ── Process with Brain ──
            if self.brain:
                response = await self.brain.process(text)
                response_text = response.text
                logger.info(f"Response: '{response_text[:80]}'")
                print(f"  Bruno: {response_text}")

                if self._on_response:
                    self._on_response(response_text, response)

                await self._speak_text(response_text)
            else:
                echo = f"I heard: {text}"
                print(f"  Bruno: {echo}")
                await self._speak_text(echo)

            # Stay in conversation
            self._last_interaction_time = time.time()
            self._conversation_mode = True

            # Don't override RECORDING if user interrupted during speech
            if self._state != self.STATE_RECORDING:
                self._return_to_listening()

        except Exception as e:
            logger.error(f"Process error: {e}", exc_info=True)
            self._return_to_listening()

    # ═══════════════════════════════════════════════════════════
    # TTS — Interruptible playback
    # ═══════════════════════════════════════════════════════════

    async def _speak_text(self, text: str):
        if not text or not self.tts:
            return

        speak_text = text[:500] + "..." if len(text) > 500 else text

        # Synthesize
        audio = None
        try:
            audio = self.tts.synthesize(speak_text)
        except Exception as e:
            logger.warning(f"TTS error: {e}")
            audio = await self._fallback_tts(speak_text)

        if audio is None or len(audio) == 0:
            return

        # Play with interrupt monitoring
        self._set_state(self.STATE_SPEAKING)
        self._is_playing = True
        self._interrupt_flag = False
        self._interrupt_frame_count = 0
        self._interrupt_buffer.clear()

        try:
            sr = getattr(self.tts, "output_sample_rate", 22050)
            audio_data = (audio * 0.8).astype(np.float32)

            sd.play(audio_data, sr)
            duration = len(audio_data) / sr
            start_t = time.time()

            while True:
                await asyncio.sleep(0.05)

                # ── Interrupted? ──
                if self._interrupt_flag:
                    sd.stop()
                    logger.info("INTERRUPTED by user")
                    print("  [INTERRUPTED]")

                    # Capture user's speech and switch to recording
                    self._audio_buffer.clear()
                    self._audio_buffer.extend(self._interrupt_buffer)
                    self._interrupt_buffer.clear()
                    self._cmd_vad.reset()
                    self._recording_start_time = time.time()
                    self._is_playing = False
                    self._set_state(self.STATE_RECORDING)
                    self._show("Listening...")
                    return

                # ── Finished naturally? ──
                elapsed = time.time() - start_t
                if elapsed >= duration + 0.3:
                    sd.stop()
                    break

                try:
                    if not sd.get_stream().active:
                        break
                except Exception:
                    if elapsed >= duration:
                        break

        except Exception as e:
            logger.error(f"Playback: {e}")
            sd.stop()
        finally:
            self._is_playing = False
            self._interrupt_flag = False
            self._interrupt_buffer.clear()

    async def _fallback_tts(self, text: str):
        """eSpeak fallback when primary TTS fails (e.g., no internet)."""
        try:
            fb = PiperTTS()
            fb._init_espeak()
            return fb.synthesize(text)
        except Exception:
            return None

    # ═══════════════════════════════════════════════════════════
    # HELPERS
    # ═══════════════════════════════════════════════════════════

    def _clean_transcript(self, text: str) -> str:
        """Remove duplicate phrases Whisper sometimes produces."""
        if not text:
            return text
        # "weather in Mumbai, weather in Mumbai" → "weather in Mumbai"
        if "," in text:
            parts = [p.strip() for p in text.split(",")]
            if (
                len(parts) == 2
                and parts[0].lower() == parts[1].lower().rstrip(".")
            ):
                return parts[0]
        if ". " in text:
            parts = [p.strip().rstrip(".") for p in text.split(". ") if p.strip()]
            if len(parts) == 2 and parts[0].lower() == parts[1].lower():
                return parts[0]
        return text

    def _go_to_sleep(self, reason: str = ""):
        logger.info(f"Sleeping: {reason}")
        self._conversation_mode = False
        self._audio_buffer.clear()
        self._wake_buffer.clear()
        self._pre_buffer.clear()
        self._wake_speech_active = False
        self._wake_silence_start = 0
        if self._cmd_vad:
            self._cmd_vad.reset()
        self._set_state(self.STATE_SLEEPING)
        self._show("Say 'Bruno' to wake me...")
        if self._on_sleep:
            self._on_sleep()

    def _return_to_listening(self):
        self._audio_buffer.clear()
        self._pre_buffer.clear()
        if self._cmd_vad:
            self._cmd_vad.reset()
        if self._conversation_mode:
            self._set_state(self.STATE_AWAKE)
        else:
            self._go_to_sleep("not in conversation")

    def _set_state(self, new_state: str):
        old = self._state
        self._state = new_state
        if old != new_state:
            logger.debug(f"State: {old} -> {new_state}")
            if self._on_state_change:
                self._on_state_change(old, new_state)

    def _show(self, msg: str):
        icons = {
            self.STATE_SLEEPING: "ZZZ",
            self.STATE_AWAKE: "EAR",
            self.STATE_RECORDING: "MIC",
            self.STATE_PROCESSING: "BRAIN",
            self.STATE_SPEAKING: "SPEAK",
        }
        tag = icons.get(self._state, "---")
        print(f"  [{tag}] {msg}")

    async def _play_beep(self, freq: int = 800, duration: float = 0.12):
        try:
            sr = 22050
            t = np.linspace(0, duration, int(sr * duration), endpoint=False)
            beep = 0.3 * np.sin(2 * np.pi * freq * t).astype(np.float32)
            fade = int(0.02 * sr)
            if 0 < fade < len(beep):
                beep[-fade:] *= np.linspace(1, 0, fade)
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None, lambda: (sd.play(beep, sr), sd.wait())
            )
        except Exception:
            pass

    # ═══════════════════════════════════════════════════════════
    # PUBLIC API
    # ═══════════════════════════════════════════════════════════

    def on_wake_word(self, cb: Callable):
        self._on_wake_word = cb

    def on_transcription(self, cb: Callable):
        self._on_transcription = cb

    def on_response(self, cb: Callable):
        self._on_response = cb

    def on_state_change(self, cb: Callable):
        self._on_state_change = cb

    def on_sleep(self, cb: Callable):
        self._on_sleep = cb

    @property
    def state(self) -> str:
        return self._state

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def is_listening(self) -> bool:
        return self._state in (self.STATE_AWAKE, self.STATE_RECORDING)

    async def process_text(self, text: str) -> Optional[str]:
        if not self.brain:
            return "No brain connected"
        r = await self.brain.process(text)
        return r.text

    def get_status(self) -> Dict[str, Any]:
        return {
            "state": self._state,
            "running": self._running,
            "initialized": self._initialized,
            "conversation_mode": self._conversation_mode,
            "is_playing": self._is_playing,
            "stt": self.stt.get_status() if self.stt else None,
            "tts": self.tts.get_status() if self.tts else None,
            "brain_connected": self.brain is not None,
        }

    async def shutdown(self):
        self._running = False
        sd.stop()
        self._set_state(self.STATE_SLEEPING)
        if self.stt:
            self.stt.unload()
        if self.tts:
            self.tts.unload()
        logger.info("Pipeline shut down")