"""
BRUNO — Birthday Auto-Wisher
Checks birthdays and sends wishes.
"""

from automations.workflows import Workflow


def create_birthday_wish_workflow(name: str) -> Workflow:
    """Create workflow to generate and send a birthday wish."""
    steps = [
        {
            "name": f"Generate wish for {name}",
            "tool": "birthday",
            "action": "generate_wish",
            "params": {"name": name},
            "output_key": "wish",
        },
        {
            "name": f"Check {name}'s contact info",
            "tool": "contacts",
            "action": "search_contact",
            "params": {"name": name},
            "output_key": "contact",
        },
    ]

    return Workflow(
        name=f"Birthday Wish for {name}",
        description=f"Generate and optionally send birthday wish to {name}",
        steps=steps,
    )