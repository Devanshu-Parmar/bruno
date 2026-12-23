"""
BRUNO — Birthday Monitor
Daily birthday checker.
"""

from datetime import date
from typing import List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("proactive.birthday_monitor")


class BirthdayMonitor:
    """Checks for birthdays today and upcoming."""

    def check_today(
        self, birthdays: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Check if anyone has a birthday today."""
        today = date.today().strftime("%m-%d")
        return [
            b for b in birthdays
            if b.get("date", "")[5:] == today
        ]

    def check_upcoming(
        self,
        birthdays: List[Dict[str, Any]],
        days_ahead: int = 7,
    ) -> List[Dict[str, Any]]:
        """Check for birthdays in the next N days."""
        from datetime import timedelta

        today = date.today()
        upcoming = []

        for b in birthdays:
            try:
                bday = date.fromisoformat(b["date"])
                next_bday = bday.replace(year=today.year)
                if next_bday < today:
                    next_bday = next_bday.replace(year=today.year + 1)
                diff = (next_bday - today).days
                if 0 < diff <= days_ahead:
                    upcoming.append({**b, "days_until": diff})
            except (ValueError, KeyError):
                continue

        return sorted(upcoming, key=lambda x: x["days_until"])