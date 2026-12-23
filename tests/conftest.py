"""
BRUNO — Test Configuration & Fixtures
Shared fixtures for all tests.
"""

import pytest
import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_audio():
    """Generate sample audio data for testing."""
    import numpy as np
    duration = 2  # seconds
    sample_rate = 16000
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    audio = 0.5 * np.sin(2 * np.pi * 440 * t).astype(np.float32)
    return audio, sample_rate


@pytest.fixture
def sample_conversation():
    """Sample conversation history."""
    return [
        {"role": "user", "content": "What's the weather?"},
        {"role": "assistant", "content": "It's 28°C in Mumbai, partly cloudy."},
        {"role": "user", "content": "Thanks! Set a reminder for 3 PM."},
        {"role": "assistant", "content": "Reminder set for 3 PM."},
    ]