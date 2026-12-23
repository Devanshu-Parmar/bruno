"""
BRUNO — Configuration Package
Central configuration loader. Import settings from here everywhere.

Usage:
    from config import settings
    print(settings.BRUNO_NAME)
    print(settings.llm.model)
    print(settings.voice.wake_word)
"""

from config.settings import Settings, get_settings

# Singleton settings instance
settings = get_settings()

__all__ = ["settings", "Settings", "get_settings"]