"""
BRUNO — Text Sentiment Analysis
Wrapper around transformer-based sentiment model.
"""

from typing import Optional, Dict, Any
from config.logging_config import get_logger

logger = get_logger("mood.text_sentiment")


class TextSentiment:
    """Transformer-based text sentiment analysis."""

    def __init__(self, model_name: str = "distilbert-base-uncased-finetuned-sst-2-english"):
        self.model_name = model_name
        self._pipeline = None

    def initialize(self):
        try:
            from transformers import pipeline
            self._pipeline = pipeline(
                "sentiment-analysis",
                model=self.model_name,
                device=-1,
            )
            logger.info(f"TextSentiment model loaded: {self.model_name}")
        except Exception as e:
            logger.warning(f"TextSentiment init failed: {e}")

    def analyze(self, text: str) -> Dict[str, Any]:
        if not self._pipeline:
            return {"label": "NEUTRAL", "score": 0.5}
        try:
            result = self._pipeline(text[:512])[0]
            return {"label": result["label"], "score": result["score"]}
        except Exception as e:
            return {"label": "NEUTRAL", "score": 0.5, "error": str(e)}