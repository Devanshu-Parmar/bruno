"""
BRUNO — Suggestion Generator
Generates contextual proactive suggestions based on user activity.
"""

from datetime import datetime
from typing import List, Dict, Any, Optional

from config.logging_config import get_logger

logger = get_logger("proactive.suggestions")


class SuggestionGenerator:
    """
    Generates proactive suggestions based on context.
    
    Examples:
    - "You have a meeting in 15 minutes"
    - "It's Sarah's birthday today — send a wish?"
    - "3 unread emails — want a summary?"
    - "Good morning! Here's your day: 2 meetings, 1 reminder"
    """

    def generate_morning_briefing(
        self,
        events: List[Dict] = None,
        reminders: List[Dict] = None,
        birthdays: List[Dict] = None,
        unread_emails: int = 0,
        weather: Optional[Dict] = None,
    ) -> str:
        """Generate a morning briefing summary."""
        parts = []
        now = datetime.now()
        hour = now.hour

        # Greeting
        if hour < 12:
            parts.append("Good morning!")
        elif hour < 17:
            parts.append("Good afternoon!")
        else:
            parts.append("Good evening!")

        # Weather
        if weather and weather.get("temperature"):
            parts.append(
                f"It's {weather['temperature']}°C outside, "
                f"{weather.get('condition', 'clear')}."
            )

        # Calendar
        if events:
            parts.append(f"You have {len(events)} event{'s' if len(events) > 1 else ''} today.")
            for e in events[:3]:
                parts.append(f"  • {e.get('summary', 'Event')} at {e.get('start', '?')[:16]}")

        # Emails
        if unread_emails > 0:
            parts.append(f"You have {unread_emails} unread email{'s' if unread_emails > 1 else ''}.")

        # Reminders
        if reminders:
            parts.append(f"{len(reminders)} reminder{'s' if len(reminders) > 1 else ''} for today.")

        # Birthdays
        if birthdays:
            names = ", ".join(b.get("name", "someone") for b in birthdays)
            parts.append(f"🎂 Birthday today: {names}!")

        if len(parts) == 1:
            parts.append("Nothing special on the agenda. Enjoy your day!")

        return " ".join(parts)

    def suggest_action(
        self,
        trigger_type: str,
        data: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        """Generate a suggestion based on a trigger."""
        suggestions = {
            "meeting_soon": {
                "message": f"📅 Meeting in {data.get('minutes', '?')} minutes: {data.get('title', 'Event')}",
                "action": "calendar:list_events",
                "priority": "high",
            },
            "conflict_detected": {
                "message": (
                    f"⚠️ Calendar conflict: '{data.get('event1', '')}' "
                    f"overlaps with '{data.get('event2', '')}'"
                ),
                "action": "calendar:check_conflicts",
                "priority": "high",
            },
            "birthday_today": {
                "message": f"🎂 It's {data.get('name', 'someone')}'s birthday! Send a wish?",
                "action": "birthday:generate_wish",
                "priority": "medium",
            },
            "unread_emails": {
                "message": f"📧 {data.get('count', 0)} new email{'s' if data.get('count', 0) > 1 else ''}",
                "action": "gmail:summarize_emails",
                "priority": "low",
            },
            "reminder_due": {
                "message": f"⏰ Reminder: {data.get('text', 'You have a reminder')}",
                "action": None,
                "priority": "high",
            },
        }

        return suggestions.get(trigger_type)