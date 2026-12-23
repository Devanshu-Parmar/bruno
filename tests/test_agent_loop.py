"""
BRUNO — Agent Loop Tests
"""

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.router import Router, INTENTS


def test_router_weather_intent():
    router = Router()
    result = router.classify("What's the weather like?")
    assert result["intent"] == "weather"
    assert result["confidence"] > 0.3


def test_router_email_intent():
    router = Router()
    result = router.classify("Check my email")
    assert result["intent"] == "email"


def test_router_calendar_intent():
    router = Router()
    result = router.classify("What's on my schedule today?")
    assert result["intent"] == "calendar"


def test_router_greeting():
    router = Router()
    result = router.classify("Hello!")
    assert result["intent"] == "conversation"


def test_router_calculator():
    router = Router()
    result = router.classify("What is 25 * 4?")
    assert result["intent"] == "calculate"


def test_router_reminder():
    router = Router()
    result = router.classify("Remind me to call John at 3 PM")
    assert result["intent"] == "reminder"


def test_router_empty_input():
    router = Router()
    result = router.classify("")
    assert result["intent"] == "conversation"
    assert result["confidence"] == 0.0


def test_all_intents_defined():
    assert len(INTENTS) > 15
    assert "weather" in INTENTS
    assert "email" in INTENTS
    assert "calendar" in INTENTS
    assert "conversation" in INTENTS