"""
BRUNO — Reminder Monitor
Checks for due reminders and fires notifications.
"""

from datetime import datetime
from typing import List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("proactive.reminder_monitor")


class ReminderMonitor:
    """
    Monitors reminders for due dates.
    Simple wrapper used by the ProactiveEngine.
    """

    def check_due_reminders(
        self, reminders: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Check which reminders are due now.
        
        Args:
            reminders: List of reminder dicts with 'remind_at' and 'completed'
        
        Returns:
            List of due reminders
        """
        now = datetime.now()
        due = []

        for r in reminders:
            if r.get("completed"):
                continue

            try:
                remind_at = datetime.fromisoformat(r["remind_at"])
                if remind_at <= now:
                    due.append(r)
            except (ValueError, KeyError):
                continue

        return due  