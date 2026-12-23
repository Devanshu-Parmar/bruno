"""
BRUNO — Calendar Monitor
Detects scheduling conflicts and upcoming events.
"""

from datetime import datetime, timedelta
from typing import List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("proactive.calendar_monitor")


class CalendarMonitor:
    """
    Monitors calendar for:
    - Scheduling conflicts (overlapping events)
    - Upcoming events (15-minute warning)
    - Back-to-back meetings
    - Long gaps in schedule
    """

    def check_conflicts(
        self, events: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Check for overlapping events.
        
        Args:
            events: List of calendar events with 'start' and 'end' times
        
        Returns:
            List of conflict pairs
        """
        conflicts = []
        sorted_events = sorted(events, key=lambda e: e.get("start", ""))

        for i in range(len(sorted_events)):
            for j in range(i + 1, len(sorted_events)):
                try:
                    e1_end = datetime.fromisoformat(
                        sorted_events[i]["end"].replace("Z", "+00:00")
                    ).replace(tzinfo=None)
                    e2_start = datetime.fromisoformat(
                        sorted_events[j]["start"].replace("Z", "+00:00")
                    ).replace(tzinfo=None)

                    if e1_end > e2_start:
                        conflicts.append({
                            "event1": sorted_events[i],
                            "event2": sorted_events[j],
                            "overlap_minutes": int(
                                (e1_end - e2_start).total_seconds() / 60
                            ),
                        })
                except (ValueError, KeyError):
                    continue

        return conflicts

    def get_upcoming(
        self,
        events: List[Dict[str, Any]],
        minutes_ahead: int = 30,
    ) -> List[Dict[str, Any]]:
        """Get events happening within the next N minutes."""
        now = datetime.now()
        upcoming = []

        for event in events:
            try:
                event_start = datetime.fromisoformat(
                    event["start"].replace("Z", "+00:00")
                ).replace(tzinfo=None)

                diff = (event_start - now).total_seconds() / 60

                if 0 < diff <= minutes_ahead:
                    upcoming.append({
                        "event": event,
                        "minutes_until": int(diff),
                    })
            except (ValueError, KeyError):
                continue

        return upcoming

    def detect_back_to_back(
        self,
        events: List[Dict[str, Any]],
        gap_threshold_minutes: int = 15,
    ) -> List[Dict[str, Any]]:
        """Detect back-to-back meetings with little gap."""
        back_to_back = []
        sorted_events = sorted(events, key=lambda e: e.get("start", ""))

        for i in range(len(sorted_events) - 1):
            try:
                e1_end = datetime.fromisoformat(
                    sorted_events[i]["end"].replace("Z", "+00:00")
                ).replace(tzinfo=None)
                e2_start = datetime.fromisoformat(
                    sorted_events[i + 1]["start"].replace("Z", "+00:00")
                ).replace(tzinfo=None)

                gap = (e2_start - e1_end).total_seconds() / 60

                if 0 <= gap <= gap_threshold_minutes:
                    back_to_back.append({
                        "event1": sorted_events[i],
                        "event2": sorted_events[i + 1],
                        "gap_minutes": int(gap),
                    })
            except (ValueError, KeyError):
                continue

        return back_to_back