"""
BRUNO — Tool Registry Tests
"""

import pytest
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from tools.base_tool import BaseTool
from tools.registry import ToolRegistry


class MockTool(BaseTool):
    name = "mock"
    description = "A test tool"
    actions = {"do_thing": "Does a thing"}

    def do_thing(self, query="", **kwargs):
        return {"result": f"Did thing with: {query}"}


def test_tool_registration():
    registry = ToolRegistry()
    tool = MockTool()
    registry.register(tool)

    assert "mock" in registry.list_tools()
    assert registry.get_tool("mock") is not None


def test_tool_execution():
    tool = MockTool()
    result = tool.execute("do_thing", query="test")
    assert result["result"] == "Did thing with: test"


def test_tool_description():
    tool = MockTool()
    desc = tool.get_description()
    assert desc["name"] == "mock"
    assert "do_thing" in desc["actions"]


def test_unknown_action():
    tool = MockTool()
    with pytest.raises(ValueError):
        tool.execute("nonexistent_action")