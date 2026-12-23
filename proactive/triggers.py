"""
BRUNO — Trigger Rules
Condition → Action rules for the proactive engine.
"""

from typing import Dict, Any, Optional, Callable
from config.logging_config import get_logger

logger = get_logger("proactive.triggers")


class TriggerRule:
    """A single condition → action trigger rule."""

    def __init__(
        self,
        name: str,
        condition: Callable,
        action: Callable,
        priority: str = "medium",
        cooldown_seconds: int = 300,
    ):
        self.name = name
        self.condition = condition
        self.action = action
        self.priority = priority
        self.cooldown_seconds = cooldown_seconds
        self._last_triggered: float = 0

    def should_fire(self, context: Dict[str, Any]) -> bool:
        """Check if this rule should fire."""
        import time
        now = time.time()
        if now - self._last_triggered < self.cooldown_seconds:
            return False
        try:
            return self.condition(context)
        except Exception:
            return False

    def fire(self, context: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Execute the action."""
        import time
        self._last_triggered = time.time()
        try:
            return self.action(context)
        except Exception as e:
            logger.error(f"Trigger '{self.name}' action error: {e}")
            return None


class TriggerEngine:
    """Manages and evaluates trigger rules."""

    def __init__(self):
        self.rules: list = []

    def add_rule(self, rule: TriggerRule):
        self.rules.append(rule)

    def evaluate(self, context: Dict[str, Any]) -> list:
        """Evaluate all rules against context. Returns fired actions."""
        results = []
        for rule in self.rules:
            if rule.should_fire(context):
                result = rule.fire(context)
                if result:
                    results.append({
                        "rule": rule.name,
                        "priority": rule.priority,
                        "result": result,
                    })
        return results