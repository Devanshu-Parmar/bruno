"""
BRUNO — Base Tool Class
Abstract base class that ALL tools must inherit from.
Provides a standard interface for the agent to discover and invoke tools.
"""

from abc import ABC, abstractmethod
from typing import Optional, List, Dict, Any

from config.logging_config import get_logger


class BaseTool(ABC):
    """
    Abstract base class for all BRUNO tools.
    
    Every tool MUST:
    1. Set `name` — unique identifier (e.g., "weather")
    2. Set `description` — what it does (used by agent for selection)
    3. Set `actions` — dict of available actions with descriptions
    4. Implement each action as a method
    
    Example:
        class WeatherTool(BaseTool):
            name = "weather"
            description = "Get weather information"
            actions = {
                "get_weather": "Get current weather for a city",
                "get_forecast": "Get weather forecast",
            }
            
            def get_weather(self, city="Mumbai", **kwargs):
                ...
    """

    # ─── MUST OVERRIDE ───
    name: str = "base_tool"
    description: str = "Base tool"
    actions: Dict[str, str] = {}

    # ─── OPTIONAL OVERRIDE ───
    version: str = "1.0.0"
    requires_auth: bool = False
    requires_internet: bool = False
    category: str = "general"

    def __init__(self):
        self.logger = get_logger(f"tools.{self.name}")
        self._initialized = False
        self._enabled = True

    async def initialize(self):
        """
        Initialize the tool. Override if setup is needed.
        Called once when the tool registry loads.
        """
        self._initialized = True

    def is_available(self) -> bool:
        """
        Check if this tool can currently be used.
        Override to add availability checks (API keys, services, etc.).
        """
        return self._enabled

    def execute(self, action: str, **params) -> Any:
        """
        Generic execute method. Routes to the correct action method.
        
        Args:
            action: Action name (must exist in self.actions)
            **params: Parameters for the action
        
        Returns:
            Action result
        """
        if action not in self.actions and not hasattr(self, action):
            available = list(self.actions.keys())
            raise ValueError(
                f"Tool '{self.name}' has no action '{action}'. "
                f"Available: {available}"
            )

        method = getattr(self, action, None)
        if method is None:
            raise NotImplementedError(
                f"Action '{action}' is listed but not implemented in {self.name}"
            )

        self.logger.debug(f"Executing {self.name}.{action}({params})")

        try:
            return method(**params)
        except TypeError as e:
            # Parameter mismatch — try with just 'query' param
            if "query" in params:
                try:
                    return method(query=params["query"])
                except TypeError:
                    pass
            raise

    def get_description(self) -> Dict[str, Any]:
        """Get tool description for the agent."""
        return {
            "name": self.name,
            "description": self.description,
            "actions": self.actions,
            "category": self.category,
            "requires_auth": self.requires_auth,
            "requires_internet": self.requires_internet,
            "available": self.is_available(),
        }

    def enable(self):
        self._enabled = True

    def disable(self):
        self._enabled = False

    async def shutdown(self):
        """Clean up resources. Override if needed."""
        pass

    def __repr__(self):
        return (
            f"{self.__class__.__name__}(name='{self.name}', "
            f"actions={list(self.actions.keys())})"
        )