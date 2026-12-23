"""
BRUNO — Memory System Tests
"""

import pytest
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from memory.short_term import ShortTermMemory


def test_short_term_add_message():
    mem = ShortTermMemory(max_messages=10)
    mem.add("user", "Hello")
    mem.add("assistant", "Hi there!")

    assert mem.message_count == 2
    assert mem.turn_count == 1


def test_short_term_sliding_window():
    mem = ShortTermMemory(max_messages=5)
    for i in range(10):
        mem.add("user", f"Message {i}")

    assert mem.message_count == 5
    messages = mem.get_messages()
    assert messages[0].content == "Message 5"


def test_short_term_chat_format():
    mem = ShortTermMemory()
    mem.add("user", "Hello")
    mem.add("assistant", "Hi!")

    chat = mem.get_chat_messages()
    assert len(chat) == 2
    assert chat[0]["role"] == "user"
    assert chat[1]["role"] == "assistant"


def test_short_term_search():
    mem = ShortTermMemory()
    mem.add("user", "The weather is nice today")
    mem.add("user", "I love pizza")

    results = mem.search("weather")
    assert len(results) == 1
    assert "weather" in results[0].content


def test_short_term_clear():
    mem = ShortTermMemory()
    mem.add("user", "Hello")
    mem.clear()

    assert mem.is_empty
    assert mem.turn_count == 0


def test_short_term_context_string():
    mem = ShortTermMemory()
    mem.add("user", "Hello")
    mem.add("assistant", "Hi there!")

    ctx = mem.get_context_string()
    assert "User: Hello" in ctx
    assert "Bruno: Hi there!" in ctx