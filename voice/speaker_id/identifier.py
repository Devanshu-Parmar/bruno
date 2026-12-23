"""
BRUNO — Speaker Identification
Recognizes who is speaking using voice embeddings.
Uses resemblyzer for speaker verification.
"""

import json
import time
import numpy as np
from typing import Optional, List, Dict, Any, Tuple
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("voice.speaker_id")


class SpeakerIdentifier:
    """
    Identifies speakers by their voice using embeddings.

    Features:
    - Enroll new speakers with voice samples
    - Identify speaker from audio
    - Confidence scoring
    - Persistent speaker profiles
    """

    def __init__(
        self,
        profiles_dir: Optional[str] = None,
        min_confidence: float = 0.7,
        min_audio_length: float = 1.5,
    ):
        self.profiles_dir = Path(
            profiles_dir or settings.speaker_id.profiles_dir
        )
        self.min_confidence = min_confidence
        self.min_audio_length = min_audio_length

        self._encoder = None
        self._profiles: Dict[str, np.ndarray] = {}
        self._initialized = False

        logger.info(f"SpeakerIdentifier created: profiles_dir={self.profiles_dir}")

    def initialize(self):
        """Load the speaker encoder and existing profiles."""
        if self._initialized:
            return

        start = time.time()

        try:
            from resemblyzer import VoiceEncoder, preprocess_wav

            self._encoder = VoiceEncoder()
            self._preprocess = preprocess_wav
            self._initialized = True

            # Load existing profiles
            self._load_profiles()

            elapsed = time.time() - start
            logger.info(
                f"SpeakerIdentifier initialized in {elapsed:.1f}s, "
                f"{len(self._profiles)} profiles loaded"
            )

        except ImportError:
            logger.warning(
                "resemblyzer not installed. Speaker ID disabled. "
                "Install with: pip install resemblyzer"
            )
            self._initialized = False
        except Exception as e:
            logger.error(f"Speaker ID init failed: {e}")
            self._initialized = False

    def _load_profiles(self):
        """Load saved speaker profiles from disk."""
        self.profiles_dir.mkdir(parents=True, exist_ok=True)

        for profile_file in self.profiles_dir.glob("speaker_*.npy"):
            try:
                name = profile_file.stem.replace("speaker_", "")
                embedding = np.load(str(profile_file))
                self._profiles[name] = embedding
                logger.debug(f"Loaded speaker profile: {name}")
            except Exception as e:
                logger.warning(f"Failed to load profile {profile_file}: {e}")

    def enroll(
        self,
        name: str,
        audio_samples: List[np.ndarray],
        sample_rate: int = 16000,
    ) -> bool:
        """
        Enroll a new speaker with voice samples.

        Args:
            name: Speaker name
            audio_samples: List of audio arrays (float32, 16kHz)
            sample_rate: Sample rate

        Returns:
            True if enrollment successful
        """
        if not self._initialized:
            self.initialize()
            if not self._initialized:
                return False

        try:
            embeddings = []
            for audio in audio_samples:
                # Ensure float32
                if audio.dtype != np.float32:
                    audio = audio.astype(np.float32)

                # Preprocess
                processed = self._preprocess(audio, source_sr=sample_rate)

                # Check minimum length
                if len(processed) / 16000 < self.min_audio_length:
                    continue

                # Get embedding
                embedding = self._encoder.embed_utterance(processed)
                embeddings.append(embedding)

            if not embeddings:
                logger.warning(f"No valid samples for speaker '{name}'")
                return False

            # Average embeddings
            avg_embedding = np.mean(embeddings, axis=0)

            # Save
            self._profiles[name] = avg_embedding
            profile_path = self.profiles_dir / f"speaker_{name}.npy"
            np.save(str(profile_path), avg_embedding)

            logger.info(
                f"Enrolled speaker '{name}' with {len(embeddings)} samples"
            )
            return True

        except Exception as e:
            logger.error(f"Enrollment error: {e}")
            return False

    def identify(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
    ) -> Tuple[Optional[str], float]:
        """
        Identify the speaker from audio.

        Args:
            audio: Audio data (float32)
            sample_rate: Sample rate

        Returns:
            Tuple of (speaker_name, confidence)
            Returns (None, 0.0) if no match or not initialized
        """
        if not self._initialized or not self._profiles:
            return None, 0.0

        try:
            if audio.dtype != np.float32:
                audio = audio.astype(np.float32)

            # Check minimum length
            if len(audio) / sample_rate < self.min_audio_length:
                return None, 0.0

            # Preprocess
            processed = self._preprocess(audio, source_sr=sample_rate)

            # Get embedding
            embedding = self._encoder.embed_utterance(processed)

            # Compare with all profiles
            best_name = None
            best_score = 0.0

            for name, profile_embedding in self._profiles.items():
                # Cosine similarity
                similarity = np.dot(embedding, profile_embedding) / (
                    np.linalg.norm(embedding) * np.linalg.norm(profile_embedding)
                )

                if similarity > best_score:
                    best_score = float(similarity)
                    best_name = name

            if best_score >= self.min_confidence:
                logger.debug(
                    f"Speaker identified: {best_name} "
                    f"(confidence={best_score:.3f})"
                )
                return best_name, best_score
            else:
                logger.debug(
                    f"No confident match. Best: {best_name} "
                    f"(confidence={best_score:.3f} < {self.min_confidence})"
                )
                return None, best_score

        except Exception as e:
            logger.error(f"Speaker identification error: {e}")
            return None, 0.0

    def list_speakers(self) -> List[str]:
        """Get list of enrolled speaker names."""
        return list(self._profiles.keys())

    def remove_speaker(self, name: str) -> bool:
        """Remove a speaker profile."""
        if name in self._profiles:
            del self._profiles[name]
            profile_path = self.profiles_dir / f"speaker_{name}.npy"
            if profile_path.exists():
                profile_path.unlink()
            logger.info(f"Removed speaker profile: {name}")
            return True
        return False

    def is_available(self) -> bool:
        """Check if speaker identification is available."""
        try:
            import resemblyzer
            return True
        except ImportError:
            return False

    def get_status(self) -> Dict[str, Any]:
        return {
            "initialized": self._initialized,
            "available": self.is_available(),
            "enrolled_speakers": list(self._profiles.keys()),
            "speaker_count": len(self._profiles),
            "min_confidence": self.min_confidence,
        }