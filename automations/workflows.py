"""
BRUNO — Workflow Engine
Defines and executes multi-step automation workflows.
"""

import asyncio
from typing import List, Dict, Any, Optional

from config.logging_config import get_logger

logger = get_logger("automations.workflows")


class Workflow:
    """A multi-step automated workflow."""

    def __init__(
        self,
        name: str,
        description: str,
        steps: List[Dict[str, Any]],
    ):
        self.name = name
        self.description = description
        self.steps = steps
        self.results: List[Dict] = []
        self.status = "pending"

    async def execute(self, brain, context: Dict[str, Any] = None):
        """Execute the workflow step by step."""
        self.status = "running"
        self.results = []
        context = context or {}

        logger.info(f"Executing workflow: {self.name}")

        for i, step in enumerate(self.steps):
            step_name = step.get("name", f"Step {i+1}")
            tool_name = step.get("tool")
            action = step.get("action")
            params = dict(step.get("params", {}))

            # Inject context from previous steps
            for key, ref in step.get("context_map", {}).items():
                if ref in context:
                    params[key] = context[ref]

            logger.info(f"  [{i+1}/{len(self.steps)}] {step_name}")

            try:
                if tool_name and brain.tool_registry:
                    tool = brain.tool_registry.get_tool(tool_name)
                    if tool:
                        method = getattr(tool, action, None)
                        if method:
                            result = method(**params)
                        else:
                            result = {"error": f"No action '{action}' on tool '{tool_name}'"}
                    else:
                        result = {"error": f"Tool '{tool_name}' not found"}
                elif step.get("llm_prompt"):
                    response = await brain.process(step["llm_prompt"])
                    result = {"text": response.text}
                else:
                    result = {"skipped": True}

                self.results.append({
                    "step": step_name,
                    "success": "error" not in result,
                    "result": result,
                })

                # Store result in context
                if step.get("output_key"):
                    context[step["output_key"]] = result

            except Exception as e:
                logger.error(f"  Workflow step error: {e}")
                self.results.append({
                    "step": step_name,
                    "success": False,
                    "result": {"error": str(e)},
                })

                if step.get("required", False):
                    self.status = "failed"
                    return self.results

        self.status = "completed"
        logger.info(f"Workflow '{self.name}' completed")
        return self.results