"""
BRUNO — Execution Planner
Converts classified intents into actionable multi-step plans.
Handles dependencies between steps and confirmation requirements.
"""

import json
from typing import Optional, List, Dict, Any
from datetime import datetime

from config import settings
from config.logging_config import get_logger

logger = get_logger("core.planner")


class ExecutionPlan:
    """Represents a multi-step execution plan."""

    def __init__(
        self,
        intent: str,
        steps: List[Dict[str, Any]],
        requires_confirmation: bool = False,
        response_template: Optional[str] = None,
        confidence: float = 0.8,
        user_input: str = "",
    ):
        self.intent = intent
        self.steps = steps
        self.requires_confirmation = requires_confirmation
        self.response_template = response_template
        self.confidence = confidence
        self.user_input = user_input
        self.created_at = datetime.now()
        self.status = "pending"
        self.results: List[Dict[str, Any]] = []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "intent": self.intent,
            "steps": self.steps,
            "requires_confirmation": self.requires_confirmation,
            "response_template": self.response_template,
            "confidence": self.confidence,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "results": self.results,
        }

    @property
    def step_count(self) -> int:
        return len(self.steps)

    @property
    def is_multi_step(self) -> bool:
        return len(self.steps) > 1

    def __repr__(self):
        return (
            f"ExecutionPlan(intent='{self.intent}', "
            f"steps={self.step_count}, status='{self.status}')"
        )


# ─── NATURAL LANGUAGE CONFIRMATION TEMPLATES ───
CONFIRMATION_TEMPLATES = {
    # Gmail
    ("gmail", "reply_email"): "I'll reply to that email for you. Want me to go ahead?",
    ("gmail", "send_email"): "I'll send that email now. Should I go ahead?",
    ("gmail", "delete_email"): "I'll move that email to trash. Are you sure?",
    ("gmail", "draft_email"): "I'll draft that email for you. Sound good?",

    # Calendar
    ("calendar", "create_event"): "I'll add that to your calendar. Should I go ahead?",
    ("calendar", "remove_event"): "I'll remove that event from your calendar. Are you sure?",

    # Reminder
    ("reminder", "add"): "I'll set that reminder for you. Go ahead?",
    ("reminder", "remove"): "I'll remove that reminder. Sure?",

    # Contacts
    ("contacts", "add"): "I'll add that contact. Sound good?",
    ("contacts", "remove"): "I'll remove that contact. Are you sure?",

    # Music
    ("music", "play_music"): "I'll play that for you. Go ahead?",

    # Documents
    ("pdf", "create"): "I'll create that PDF for you. Should I proceed?",
    ("word", "create"): "I'll create that document for you. Should I proceed?",
    ("excel", "create"): "I'll create that spreadsheet. Should I proceed?",
    ("powerpoint", "create"): "I'll create that presentation. Should I proceed?",

    # WhatsApp
    ("whatsapp", "send_message"): "I'll send that WhatsApp message. Go ahead?",

    # Travel
    ("flight", "search"): "I'll search for flights. Proceed?",
    ("hotel", "search"): "I'll search for hotels. Proceed?",
}

# Fallback templates by tool
TOOL_CONFIRMATION_TEMPLATES = {
    "gmail": "I'll handle that email for you. Should I go ahead?",
    "calendar": "I'll update your calendar. Should I proceed?",
    "reminder": "I'll take care of that reminder. Go ahead?",
    "contacts": "I'll update your contacts. Sound good?",
    "music": "I'll handle the music. Go ahead?",
    "whatsapp": "I'll send that message. Should I proceed?",
    "maps": "I'll look that up. Proceed?",
}

# Fallback templates by action keyword
ACTION_CONFIRMATION_TEMPLATES = {
    "send": "I'll send that for you. Should I go ahead?",
    "delete": "I'll delete that. Are you sure?",
    "remove": "I'll remove that. Are you sure?",
    "create": "I'll create that for you. Should I proceed?",
    "reply": "I'll send that reply. Want me to go ahead?",
    "draft": "I'll draft that for you. Sound good?",
    "add": "I'll add that. Go ahead?",
}


class Planner:
    """
    Creates execution plans from reasoning outputs.
    """

    def __init__(self, model_manager=None):
        self.llm = model_manager
        logger.info("Planner initialized")

    def create_plan(
        self,
        user_input: str,
        intent: str,
        reasoning: Optional[Dict[str, Any]] = None,
        tool_selection: Optional[Dict[str, Any]] = None,
        context: str = "",
    ) -> ExecutionPlan:
        """
        Create an execution plan from reasoning output.
        """
        # ─── IF REASONING PROVIDED FULL PLAN ───
        if reasoning and reasoning.get("execution_plan"):
            steps = reasoning["execution_plan"]
            return ExecutionPlan(
                intent=intent,
                steps=steps,
                requires_confirmation=any(
                    s.get("needs_confirmation", False) for s in steps
                ),
                response_template=reasoning.get("response_template"),
                confidence=reasoning.get("confidence", 0.8),
                user_input=user_input,
            )

        # ─── IF TOOL SELECTION PROVIDED ───
        if tool_selection and tool_selection.get("tool_calls"):
            steps = []
            for i, tc in enumerate(tool_selection["tool_calls"], 1):
                steps.append({
                    "step": i,
                    "tool": tc["tool"],
                    "action": tc.get("action", "execute"),
                    "params": tc.get("params", {}),
                    "depends_on": i - 1 if i > 1 else None,
                    "needs_confirmation": tc.get("needs_confirmation", False),
                })

            return ExecutionPlan(
                intent=intent,
                steps=steps,
                requires_confirmation=any(
                    s["needs_confirmation"] for s in steps
                ),
                confidence=0.8,
                user_input=user_input,
            )

        # ─── NO TOOLS NEEDED (conversation) ───
        if intent == "conversation" or (
            tool_selection and not tool_selection.get("needs_tool", True)
        ):
            return ExecutionPlan(
                intent=intent,
                steps=[],
                requires_confirmation=False,
                confidence=0.9,
                user_input=user_input,
            )

        # ─── FALLBACK: ASK LLM TO PLAN ───
        if self.llm and self.llm.is_available:
            return self._llm_plan(user_input, intent, context)

        # ─── ABSOLUTE FALLBACK: Empty plan ───
        logger.warning(f"Could not create plan for intent '{intent}'")
        return ExecutionPlan(
            intent=intent,
            steps=[],
            requires_confirmation=False,
            confidence=0.3,
            user_input=user_input,
        )

    def _llm_plan(
        self, user_input: str, intent: str, context: str
    ) -> ExecutionPlan:
        """Use LLM to create a plan for complex requests."""
        prompt = self.llm.prompts.planning_prompt(
            user_input=user_input,
            available_tools=", ".join(
                name
                for name, enabled in settings.tools_config.enabled_tools.items()
                if enabled
            ),
            context=context,
        )

        try:
            result = self.llm.extract_json(
                prompt=prompt,
                temperature=0.3,
                max_tokens=512,
            )

            if result:
                steps = result.get("steps", [])
                return ExecutionPlan(
                    intent=result.get("intent", intent),
                    steps=steps,
                    requires_confirmation=result.get("requires_confirmation", False),
                    response_template=result.get("response_template"),
                    confidence=0.7,
                    user_input=user_input,
                )

        except Exception as e:
            logger.error(f"LLM planning error: {e}")

        return ExecutionPlan(
            intent=intent,
            steps=[],
            confidence=0.3,
            user_input=user_input,
        )

    def create_complex_plan(
        self,
        user_input: str,
        steps_description: List[str],
    ) -> ExecutionPlan:
        """
        Create a plan for predefined complex workflows.
        Used by automations (trip planning, conflict resolution, etc.)
        """
        steps = []
        for i, desc in enumerate(steps_description, 1):
            if ":" in desc:
                tool, action = desc.split(":", 1)
                steps.append({
                    "step": i,
                    "tool": tool.strip(),
                    "action": action.strip(),
                    "params": {"query": user_input},
                    "depends_on": i - 1 if i > 1 else None,
                    "needs_confirmation": False,
                })
            else:
                steps.append({
                    "step": i,
                    "tool": "conversation",
                    "action": desc,
                    "params": {},
                    "depends_on": i - 1 if i > 1 else None,
                    "needs_confirmation": False,
                })

        return ExecutionPlan(
            intent="complex_workflow",
            steps=steps,
            requires_confirmation=True,
            confidence=0.85,
            user_input=user_input,
        )

    def should_confirm(self, plan: ExecutionPlan) -> Optional[str]:
        """
        Check if the plan needs user confirmation before execution.
        Returns a NATURAL LANGUAGE confirmation message or None.
        """
        if not plan.requires_confirmation:
            return None

        # Find steps that need confirmation
        confirm_steps = [
            s for s in plan.steps if s.get("needs_confirmation", False)
        ]

        if not confirm_steps:
            return None

        # ─── BUILD NATURAL LANGUAGE CONFIRMATION ───
        
        # Single step — use specific template
        if len(confirm_steps) == 1:
            step = confirm_steps[0]
            tool = step.get("tool", "")
            action = step.get("action", "")
            params = step.get("params", {})

            # Try exact (tool, action) template
            template = CONFIRMATION_TEMPLATES.get((tool, action))
            if template:
                return self._personalize_confirmation(template, step, plan)

            # Try tool-level template
            template = TOOL_CONFIRMATION_TEMPLATES.get(tool)
            if template:
                return self._personalize_confirmation(template, step, plan)

            # Try action keyword template
            for keyword, tmpl in ACTION_CONFIRMATION_TEMPLATES.items():
                if keyword in action.lower():
                    return self._personalize_confirmation(tmpl, step, plan)

            # Generic fallback
            return f"I'm about to handle that for you. Should I go ahead?"

        # Multiple steps — build a summary
        step_descriptions = []
        for step in confirm_steps:
            tool = step.get("tool", "")
            action = step.get("action", "")
            desc = self._describe_action(tool, action)
            step_descriptions.append(f"  • {desc}")

        return (
            "Here's what I'll do:\n"
            + "\n".join(step_descriptions)
            + "\nShould I go ahead?"
        )

    def _personalize_confirmation(
        self, template: str, step: Dict, plan: ExecutionPlan
    ) -> str:
        """Add context to the confirmation message."""
        params = step.get("params", {})
        tool = step.get("tool", "")
        action = step.get("action", "")

        # Add recipient info for email
        if tool == "gmail":
            to = params.get("to", "")
            from_sender = params.get("from_sender", "")
            subject = params.get("subject", "")

            if action in ("reply_email", "reply"):
                if from_sender:
                    return f"I'll reply to {from_sender}. Should I go ahead?"
                elif subject:
                    return f"I'll reply to the email about '{subject}'. Should I go ahead?"

            if action in ("send_email", "send"):
                if to:
                    return f"I'll send that email to {to}. Should I go ahead?"

            if action in ("delete_email", "delete"):
                if subject:
                    return f"I'll delete the email about '{subject}'. Are you sure?"

        # Add event info for calendar
        if tool == "calendar" and action == "create_event":
            title = params.get("title", params.get("summary", ""))
            if title:
                return f"I'll add '{title}' to your calendar. Should I proceed?"

        return template

    def _describe_action(self, tool: str, action: str) -> str:
        """Convert tool.action into human-readable description."""
        descriptions = {
            ("gmail", "read_emails"): "Read your emails",
            ("gmail", "send_email"): "Send the email",
            ("gmail", "reply_email"): "Reply to the email",
            ("gmail", "draft_email"): "Draft the email",
            ("gmail", "delete_email"): "Delete the email",
            ("gmail", "search_emails"): "Search your emails",
            ("gmail", "summarize_emails"): "Summarize your emails",
            ("calendar", "list_events"): "Check your calendar",
            ("calendar", "create_event"): "Add to your calendar",
            ("calendar", "remove_event"): "Remove from your calendar",
            ("reminder", "add"): "Set a reminder",
            ("reminder", "list"): "Show your reminders",
            ("reminder", "remove"): "Remove the reminder",
            ("weather", "current"): "Check the weather",
            ("weather", "forecast"): "Get the forecast",
            ("music", "play_music"): "Play music",
            ("music", "pause_music"): "Pause the music",
            ("news", "get_headlines"): "Get the news",
            ("news", "search_news"): "Search the news",
            ("news", "get_article_detail"): "Get article details",
            ("contacts", "add"): "Add the contact",
            ("contacts", "search"): "Find the contact",
            ("maps", "get_directions"): "Get directions",
            ("pdf", "create"): "Create a PDF",
            ("word", "create"): "Create a document",
            ("excel", "create"): "Create a spreadsheet",
            ("powerpoint", "create"): "Create a presentation",
            ("whatsapp", "send_message"): "Send a WhatsApp message",
        }

        desc = descriptions.get((tool, action))
        if desc:
            return desc

        # Generate from action name
        action_readable = action.replace("_", " ").title()
        return f"{action_readable} via {tool}"