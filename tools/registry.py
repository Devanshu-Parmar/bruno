"""
BRUNO — Tool Registry
Auto-discovers, registers, and manages all available tools.
Provides tool lookup for the agent/executor.
"""

import asyncio
from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger
from tools.base_tool import BaseTool

logger = get_logger("tools.registry")


class ToolRegistry:
    """
    Central registry for all BRUNO tools.
    
    Handles:
    - Auto-discovery and registration
    - Enable/disable per settings
    - Tool lookup by name
    - Lifecycle management
    """

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}
        self._initialized = False

    async def initialize(self):
        """Discover and register all enabled tools."""
        if self._initialized:
            return

        logger.info("Initializing Tool Registry...")
        self._register_all_tools()

        # Initialize each tool
        for name, tool in list(self._tools.items()):
            try:
                await tool.initialize()
                logger.info(f"  ✓ {name}")
            except Exception as e:
                logger.warning(f"  ⚠ {name}: {e}")

        self._initialized = True
        logger.info(f"Tool Registry: {len(self._tools)} tools registered")

    def _register_all_tools(self):
        """Import and register all tool classes."""

        tool_imports = [
            # ─── INTELLIGENCE ───
            ("weather", "tools.intelligence.weather_tool", "WeatherTool"),
            ("news", "tools.intelligence.news_tool", "NewsTool"),
            ("calculator", "tools.intelligence.calculator_tool", "CalculatorTool"),
            ("unit_converter", "tools.intelligence.unit_converter_tool", "UnitConverterTool"),
            ("code_helper", "tools.intelligence.code_helper_tool", "CodeHelperTool"),
            ("recipe", "tools.intelligence.recipe_tool", "RecipeTool"),
            ("entertainment", "tools.intelligence.entertainment_tool", "EntertainmentTool"),
            ("quotes", "tools.intelligence.quotes_tool", "QuotesTool"),
            # ─── COMMUNICATION ───
            ("gmail", "tools.communication.gmail_tool", "GmailTool"),
            ("whatsapp", "tools.communication.whatsapp_tool", "WhatsAppTool"),
            # ─── PRODUCTIVITY ───
            ("calendar", "tools.productivity.calendar_tool", "CalendarTool"),
            ("reminder", "tools.productivity.reminder_tool", "ReminderTool"),
            ("contacts", "tools.productivity.contacts_tool", "ContactsTool"),
            ("pdf", "tools.productivity.documents.pdf_tool", "PDFTool"),
            ("word", "tools.productivity.documents.word_tool", "WordTool"),
            ("excel", "tools.productivity.documents.excel_tool", "ExcelTool"),
            ("pptx", "tools.productivity.documents.pptx_tool", "PPTXTool"),
            # ─── TRAVEL ───
            ("maps", "tools.travel.maps_tool", "MapsTool"),
            ("flight", "tools.travel.flight_tool", "FlightTool"),
            ("hotel", "tools.travel.hotel_tool", "HotelTool"),
            ("itinerary", "tools.travel.itinerary_tool", "ItineraryTool"),
            # ─── LIFESTYLE ───
            ("music", "tools.lifestyle.music_tool", "MusicTool"),
            ("birthday", "tools.lifestyle.birthday_tool", "BirthdayTool"),
        ]

        for tool_name, module_path, class_name in tool_imports:
            # Check if tool is enabled in settings
            if not settings.is_tool_enabled(tool_name):
                logger.debug(f"  ⊘ {tool_name} (disabled in config)")
                continue

            try:
                import importlib
                module = importlib.import_module(module_path)
                tool_class = getattr(module, class_name)
                tool_instance = tool_class()
                self._tools[tool_name] = tool_instance
            except ImportError as e:
                logger.debug(f"  ⊘ {tool_name}: module not found ({e})")
            except Exception as e:
                logger.warning(f"  ⚠ {tool_name}: {e}")

    def register(self, tool: BaseTool):
        """Manually register a tool."""
        self._tools[tool.name] = tool
        logger.info(f"Registered tool: {tool.name}")

    def get_tool(self, name: str) -> Optional[BaseTool]:
        """Get a tool by name."""
        tool = self._tools.get(name)
        if tool and tool.is_available():
            return tool
        return None

    def list_tools(self) -> List[str]:
        """List all registered tool names."""
        return [
            name for name, tool in self._tools.items()
            if tool.is_available()
        ]

    def get_tool_descriptions(self) -> List[Dict[str, Any]]:
        """Get descriptions of all available tools (for agent)."""
        return [
            tool.get_description()
            for tool in self._tools.values()
            if tool.is_available()
        ]

    def get_tools_summary(self) -> str:
        """Get a formatted summary of all tools for LLM context."""
        lines = []
        for name, tool in sorted(self._tools.items()):
            if tool.is_available():
                actions = ", ".join(tool.actions.keys())
                lines.append(f"- {name}: {tool.description} [actions: {actions}]")
        return "\n".join(lines)

    async def shutdown(self):
        """Shut down all tools."""
        for name, tool in self._tools.items():
            try:
                await tool.shutdown()
            except Exception as e:
                logger.warning(f"Tool shutdown error ({name}): {e}")
        logger.info("Tool Registry shut down")