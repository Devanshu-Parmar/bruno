"""
BRUNO — Voice Emotion Detection
Analyzes voice characteristics (pitch, energy, speaking rate) for emotion cues.
"""

import numpy as np
from typing import Optional, Dict, Any

from config.logging_config import get_logger

logger = get_logger("mood.voice_emotion")


class VoiceEmotion:
    """
    Detects emotion from voice audio features.
    Uses librosa for feature extraction.
    """

    def analyze(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
    ) -> Dict[str, Any]:
        """
        Analyze voice for emotional cues.
        
        Features extracted:
        - Pitch (F0): high pitch → excited/stressed, low → sad/tired
        - Energy (RMS): high → excited/angry, low → sad/tired
        - Speaking rate: fast → excited/stressed, slow → sad/tired
        - Pitch variation: high → animated, low → monotone/sad
        """
        try:
            import librosa

            # Ensure float32
            if audio.dtype != np.float32:
                audio = audio.astype(np.float32)

            # Extract features
            # 1. Pitch (F0)
            pitches, magnitudes = librosa.piptrack(
                y=audio, sr=sample_rate, fmin=50, fmax=400
            )
            pitch_values = []
            for t in range(pitches.shape[1]):
                idx = magnitudes[:, t].argmax()
                pitch = pitches[idx, t]
                if pitch > 0:
                    pitch_values.append(pitch)

            avg_pitch = float(np.mean(pitch_values)) if pitch_values else 150.0
            pitch_std = float(np.std(pitch_values)) if pitch_values else 0.0

            # 2. Energy (RMS)
            rms = librosa.feature.rms(y=audio)[0]
            avg_energy = float(np.mean(rms))

            # 3. Speaking rate (zero crossings as proxy)
            zcr = librosa.feature.zero_crossing_rate(audio)[0]
            avg_zcr = float(np.mean(zcr))

            # 4. Spectral centroid (brightness)
            spectral_centroid = librosa.feature.spectral_centroid(y=audio, sr=sample_rate)[0]
            avg_centroid = float(np.mean(spectral_centroid))

            # ─── CLASSIFY ───
            emotion = self._classify_emotion(
                avg_pitch, pitch_std, avg_energy, avg_zcr, avg_centroid
            )

            return {
                "emotion": emotion,
                "features": {
                    "avg_pitch": round(avg_pitch, 1),
                    "pitch_variation": round(pitch_std, 1),
                    "energy": round(avg_energy, 4),
                    "speaking_rate": round(avg_zcr, 4),
                    "brightness": round(avg_centroid, 1),
                },
                "confidence": 0.6,  # Voice emotion is less reliable
            }

        except ImportError:
            logger.debug("librosa not available for voice emotion")
            return {"emotion": "neutral", "confidence": 0.0}
        except Exception as e:
            logger.debug(f"Voice emotion error: {e}")
            return {"emotion": "neutral", "confidence": 0.0}

    def _classify_emotion(
        self,
        pitch: float,
        pitch_var: float,
        energy: float,
        zcr: float,
        centroid: float,
    ) -> str:
        """Simple rule-based emotion classification from voice features."""
        # High energy + high pitch + high variation → excited/happy
        if energy > 0.05 and pitch > 200 and pitch_var > 40:
            return "excited"

        # High energy + high pitch + low variation → angry
        if energy > 0.05 and pitch > 180 and pitch_var < 30:
            return "angry"

        # Low energy + low pitch → sad/tired
        if energy < 0.02 and pitch < 140:
            return "sad"

        # Medium-high energy + high speaking rate → stressed
        if energy > 0.03 and zcr > 0.1:
            return "stressed"

        # Low energy + medium pitch → tired
        if energy < 0.025:
            return "tired"

        return "neutral"