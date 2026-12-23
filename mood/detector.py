"""
BRUNO — Mood Detector
Combined text + voice sentiment analysis.
Adjusts Bruno's response style based on detected mood.
"""

from typing import Optional, Dict, Any, Tuple

from config.logging_config import get_logger

logger = get_logger("mood.detector")


class MoodDetector:
    """
    Detects user mood from text and (optionally) voice.
    
    Returns:
    - mood: happy, sad, angry, neutral, excited, stressed, tired
    - confidence: 0.0 - 1.0
    """

    MOOD_KEYWORDS = {
        "happy": [
            "great", "awesome", "amazing", "wonderful", "fantastic",
            "excited", "love", "happy", "glad", "thrilled", "yay",
            "perfect", "excellent", "brilliant",
        ],
        "sad": [
            "sad", "unhappy", "depressed", "down", "lonely",
            "disappointed", "miserable", "upset", "heartbroken",
            "terrible", "awful", "worst",
        ],
        "angry": [
            "angry", "furious", "mad", "annoyed", "frustrated",
            "irritated", "hate", "stupid", "ridiculous", "unfair",
            "disgusting", "outraged",
        ],
        "stressed": [
            "stressed", "overwhelmed", "anxious", "worried",
            "nervous", "pressure", "deadline", "busy", "hectic",
            "too much", "can't handle",
        ],
        "tired": [
            "tired", "exhausted", "sleepy", "drained", "fatigue",
            "worn out", "need rest", "long day",
        ],
        "excited": [
            "can't wait", "so excited", "pumped", "thrilling",
            "hyped", "looking forward", "amazing news",
        ],
    }

    def __init__(self):
        self._text_model = None
        self._initialized = False
        logger.info("MoodDetector created")

    def initialize(self):
        """Initialize sentiment model (optional — keyword fallback always works)."""
        if self._initialized:
            return

        try:
            from transformers import pipeline
            self._text_model = pipeline(
                "sentiment-analysis",
                model="distilbert-base-uncased-finetuned-sst-2-english",
                device=-1,  # CPU
            )
            logger.info("Sentiment model loaded")
        except ImportError:
            logger.info("transformers not available, using keyword-based mood detection")
        except Exception as e:
            logger.warning(f"Sentiment model load failed: {e}")

        self._initialized = True

    def detect_from_text(self, text: str) -> Dict[str, Any]:
        """
        Detect mood from text.
        
        Args:
            text: User's message
        
        Returns:
            {"mood": str, "confidence": float, "method": str}
        """
        if not text or not text.strip():
            return {"mood": "neutral", "confidence": 0.0, "method": "empty"}

        # ─── KEYWORD-BASED DETECTION (always available) ───
        keyword_result = self._keyword_detect(text)

        # ─── ML-BASED DETECTION (if model loaded) ───
        ml_result = None
        if self._text_model:
            ml_result = self._ml_detect(text)

        # ─── COMBINE RESULTS ───
        if ml_result and ml_result["confidence"] > 0.8:
            # Trust ML model for high-confidence results
            return ml_result
        elif keyword_result["confidence"] > 0.5:
            return keyword_result
        elif ml_result:
            return ml_result
        else:
            return keyword_result

    def _keyword_detect(self, text: str) -> Dict[str, Any]:
        """Keyword-based mood detection."""
        text_lower = text.lower()
        scores = {}

        for mood, keywords in self.MOOD_KEYWORDS.items():
            count = sum(1 for kw in keywords if kw in text_lower)
            if count > 0:
                scores[mood] = count / len(keywords)

        if scores:
            best_mood = max(scores, key=scores.get)
            confidence = min(scores[best_mood] * 3, 1.0)  # Scale up
            return {
                "mood": best_mood,
                "confidence": confidence,
                "method": "keyword",
            }

        return {"mood": "neutral", "confidence": 0.5, "method": "keyword"}

    def _ml_detect(self, text: str) -> Optional[Dict[str, Any]]:
        """ML-based sentiment detection."""
        try:
            result = self._text_model(text[:512])[0]
            label = result["label"]  # POSITIVE or NEGATIVE
            score = result["score"]

            if label == "POSITIVE":
                if score > 0.95:
                    mood = "happy"
                else:
                    mood = "neutral"
            else:
                if score > 0.95:
                    mood = "sad"
                elif score > 0.8:
                    mood = "stressed"
                else:
                    mood = "neutral"

            return {
                "mood": mood,
                "confidence": score,
                "method": "ml",
                "raw_label": label,
            }
        except Exception as e:
            logger.debug(f"ML detection error: {e}")
            return None

    def get_response_adjustment(self, mood: str) -> str:
        """Get instructions for adjusting response based on mood."""
        adjustments = {
            "happy": "Match the user's positive energy. Be enthusiastic.",
            "sad": "Be empathetic and gentle. Offer support.",
            "angry": "Stay calm and professional. Be solution-focused.",
            "stressed": "Be efficient and reassuring. Don't add unnecessary info.",
            "tired": "Be brief and supportive. Suggest rest if appropriate.",
            "excited": "Share their excitement! Be upbeat.",
            "neutral": "Be your normal helpful self.",
        }
        return adjustments.get(mood, adjustments["neutral"])