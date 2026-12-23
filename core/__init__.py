"""
BRUNO — Core Brain Package
The central intelligence: LLM, Agent, Planner, Executor, Router.

Usage:
    from core.brain import Brain
    
    brain = Brain()
    response = await brain.process("What's the weather?")
"""

from core.brain import Brain

__all__ = ["Brain"]