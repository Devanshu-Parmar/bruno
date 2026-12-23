"""
BRUNO — Memory System Package
Short-term, long-term, profiles, conversation storage, and RAG retrieval.

Usage:
    from memory.manager import MemoryManager
    
    memory = MemoryManager()
    await memory.initialize()
    await memory.store_conversation("Hello", "Hi there!", "greeting")
    results = await memory.retrieve("What did we talk about?")
"""

from memory.manager import MemoryManager

__all__ = ["MemoryManager"]