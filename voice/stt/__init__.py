"""BRUNO — Speech-to-Text Engines"""
from voice.stt.whisper_stt import WhisperSTT
from voice.stt.vosk_stt import VoskSTT
__all__ = ["WhisperSTT", "VoskSTT"]