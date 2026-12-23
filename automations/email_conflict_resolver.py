"""
BRUNO — Email Scheduling Conflict Resolver
Detects meetings in emails, checks calendar, resolves conflicts.
"""

from automations.workflows import Workflow
from config.logging_config import get_logger

logger = get_logger("automations.email_conflict")


def create_conflict_resolution_workflow() -> Workflow:
    """Create workflow to detect and resolve email-calendar conflicts."""
    steps = [
        {
            "name": "Check unread emails",
            "tool": "gmail",
            "action": "read_emails",
            "params": {"count": 5, "unread_only": True},
            "output_key": "emails",
        },
        {
            "name": "Check today's calendar",
            "tool": "calendar",
            "action": "list_events",
            "params": {"days": 3, "count": 20},
            "output_key": "events",
        },
        {
            "name": "Analyze for conflicts",
            "llm_prompt": (
                "Check if any of the recent emails mention meetings "
                "that conflict with existing calendar events. "
                "Report any conflicts found."
            ),
            "output_key": "analysis",
        },
    ]

    return Workflow(
        name="Email Conflict Resolution",
        description="Check emails for meetings and detect calendar conflicts",
        steps=steps,
    )