"""
BRUNO — LLM Abstraction Layer
Supports Ollama (primary) and llama-cpp-python (fallback).
"""

from core.llm.model_manager import ModelManager

__all__ = ["ModelManager"]