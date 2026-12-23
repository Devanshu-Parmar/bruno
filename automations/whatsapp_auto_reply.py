"""
BRUNO — WhatsApp Auto-Reply
Smart auto-reply for WhatsApp messages.
"""

from automations.workflows import Workflow


def create_auto_reply_workflow(
    contact: str,
    message: str = "Thanks for your message! I'll get back to you soon.",
) -> Workflow:
    """Create a WhatsApp auto-reply workflow."""
    steps = [
        {
            "name": f"Send auto-reply to {contact}",
            "tool": "whatsapp",
            "action": "send_message",
            "params": {"contact": contact, "message": message},
            "output_key": "reply_result",
        },
    ]

    return Workflow(
        name=f"Auto-reply to {contact}",
        description=f"Send an auto-reply to {contact} on WhatsApp",
        steps=steps,
    )