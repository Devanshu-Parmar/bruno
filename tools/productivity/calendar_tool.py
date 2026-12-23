"""
BRUNO — Calendar Tool
Google Calendar integration: view, add, edit, delete events.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any

from config import settings
from tools.base_tool import BaseTool


class CalendarTool(BaseTool):
    name = "calendar"
    description = "View, add, edit, and delete Google Calendar events. Check for scheduling conflicts."
    category = "productivity"
    requires_auth = True
    requires_internet = True
    actions = {
        "list_events": "List upcoming calendar events",
        "add_event": "Add a new calendar event",
        "delete_event": "Delete a calendar event",
        "check_conflicts": "Check for scheduling conflicts",
    }

    # ─── TIMEZONE (IST = UTC+5:30) ───
    LOCAL_TZ_NAME = "Asia/Kolkata"
    LOCAL_TZ_OFFSET = timezone(timedelta(hours=5, minutes=30))

    def __init__(self):
        super().__init__()
        self._service = None
        self._last_events = []

    def _get_service(self):
        """Get Google Calendar API service."""
        if self._service:
            return self._service

        try:
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
            from google.auth.transport.requests import Request
            from googleapiclient.discovery import build
            import os

            creds = None
            token_path = settings.google.token_path
            creds_path = settings.google.credentials_path

            if not creds_path or not os.path.exists(creds_path):
                self.logger.error(
                    "Google credentials not found. "
                    f"Place at: {creds_path}"
                )
                return None

            if os.path.exists(token_path):
                creds = Credentials.from_authorized_user_file(
                    token_path, settings.google.scopes
                )

            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        creds_path, settings.google.scopes
                    )
                    creds = flow.run_local_server(port=0)
                with open(token_path, "w") as f:
                    f.write(creds.to_json())

            self._service = build("calendar", "v3", credentials=creds)
            return self._service

        except Exception as e:
            self.logger.error(f"Calendar auth error: {e}")
            return None

    def _to_local_time(self, dt_string: str) -> datetime:
        """
        Convert a datetime string from Google Calendar to local time.
        Handles both 'Z' suffix (UTC) and offset formats like '+05:30'.
        """
        try:
            # Handle 'Z' suffix (UTC)
            if dt_string.endswith("Z"):
                dt = datetime.fromisoformat(dt_string.replace("Z", "+00:00"))
            else:
                dt = datetime.fromisoformat(dt_string)

            # Convert to local timezone
            local_dt = dt.astimezone(self.LOCAL_TZ_OFFSET)
            return local_dt
        except Exception:
            # If parsing fails, try basic parse
            try:
                return datetime.fromisoformat(dt_string)
            except Exception:
                return datetime.now()

    def _format_time(self, dt_string: str) -> str:
        """Format a datetime string for display in local time."""
        local_dt = self._to_local_time(dt_string)
        return local_dt.strftime("%I:%M %p")

    def _format_date_time(self, dt_string: str) -> str:
        """Format a datetime string with date for display."""
        local_dt = self._to_local_time(dt_string)
        return local_dt.strftime("%a %b %d, %I:%M %p")

    def _parse_days_from_query(self, query: str) -> int:
        """Parse how many days to look ahead from user query."""
        query_lower = query.lower()

        if "today" in query_lower:
            return 1
        elif "tomorrow" in query_lower:
            return 2
        elif "this week" in query_lower or "week" in query_lower:
            return 7
        elif "this month" in query_lower or "month" in query_lower:
            return 30
        elif "next" in query_lower and "days" in query_lower:
            # "next 3 days", "next 5 days"
            import re
            match = re.search(r'next\s+(\d+)\s+days', query_lower)
            if match:
                return int(match.group(1))
        
        return 7  # Default: 1 week

    # ════════════════════════════════════════════════════════
    # LIST EVENTS
    # ════════════════════════════════════════════════════════

    def list_events(
        self,
        days: int = 0,
        date: str = "",
        count: int = 10,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        List calendar events.
        
        Args:
            days: Look ahead N days from today
            date: Specific date in YYYY-MM-DD format (overrides days)
            count: Max events to return
        """
        service = self._get_service()
        if not service:
            return {"error": "Google Calendar not authenticated. Enable Calendar API in Google Cloud Console."}

        query = kwargs.get("query", "")
        
        # Parse days from query if not specified
        if days == 0 and not date:
            days = self._parse_days_from_query(query)

        try:
            now_local = datetime.now(self.LOCAL_TZ_OFFSET)

            if date:
                # ── Specific date requested ──
                try:
                    target_date = datetime.strptime(date, "%Y-%m-%d")
                    # Start of that day
                    start_local = target_date.replace(
                        hour=0, minute=0, second=0,
                        tzinfo=self.LOCAL_TZ_OFFSET
                    )
                    # End of that day
                    end_local = target_date.replace(
                        hour=23, minute=59, second=59,
                        tzinfo=self.LOCAL_TZ_OFFSET
                    )
                    period_display = target_date.strftime("%A, %B %d")
                except ValueError:
                    # Bad date format, fall back to today
                    start_local = now_local
                    end_local = now_local.replace(hour=23, minute=59, second=59)
                    period_display = "today"
            elif days == 1:
                # Today
                start_local = now_local
                end_local = now_local.replace(hour=23, minute=59, second=59)
                period_display = "today"
            else:
                # N days ahead
                start_local = now_local
                end_local = now_local + timedelta(days=days)
                period_display = f"the next {days} days"

            # Convert to UTC for API
            start_utc = start_local.astimezone(timezone.utc).isoformat()
            end_utc = end_local.astimezone(timezone.utc).isoformat()

            result = service.events().list(
                calendarId="primary",
                timeMin=start_utc,
                timeMax=end_utc,
                maxResults=count,
                singleEvents=True,
                orderBy="startTime",
                timeZone=self.LOCAL_TZ_NAME,
            ).execute()

            events = []
            for event in result.get("items", []):
                start_raw = event["start"].get("dateTime", event["start"].get("date", ""))
                end_raw = event["end"].get("dateTime", event["end"].get("date", ""))

                is_all_day = "dateTime" not in event["start"]

                if is_all_day:
                    start_display = start_raw
                    end_display = end_raw
                    time_str_val = "All day"
                else:
                    start_display = self._format_date_time(start_raw)
                    end_display = self._format_time(end_raw)
                    time_str_val = f"{self._format_time(start_raw)} - {end_display}"

                events.append({
                    "id": event["id"],
                    "summary": event.get("summary", "No Title"),
                    "start": start_raw,
                    "end": end_raw,
                    "start_display": start_display,
                    "end_display": end_display,
                    "time": time_str_val,
                    "location": event.get("location", ""),
                    "description": event.get("description", ""),
                    "is_all_day": is_all_day,
                })

            self._last_events = events

            if not events:
                return {
                    "events": [],
                    "count": 0,
                    "formatted": f"No events found for {period_display}. Your schedule is clear!",
                }

            summary_parts = [f"Your schedule for {period_display} ({len(events)} event{'s' if len(events) > 1 else ''}):"]

            for i, e in enumerate(events, 1):
                location_str = f" at {e['location']}" if e['location'] else ""
                summary_parts.append(
                    f"  {i}. {e['time']}: {e['summary']}{location_str}"
                )

            return {
                "events": events,
                "count": len(events),
                "formatted": "\n".join(summary_parts),
            }

        except Exception as e:
            self.logger.error(f"Calendar list error: {e}")
            return {"error": str(e)}
        
    
    def _parse_date_from_query(self, query: str) -> str:
        """Extract a specific date from query. Returns YYYY-MM-DD or empty string."""
        import re
        query_lower = query.lower()
        now = datetime.now()
        
        # "today"
        if "today" in query_lower:
            return now.strftime("%Y-%m-%d")
        
        # "tomorrow"
        if "tomorrow" in query_lower:
            return (now + timedelta(days=1)).strftime("%Y-%m-%d")
        
        # "13th february", "february 13", "13 february"
        months = {
            "january": 1, "february": 2, "march": 3, "april": 4,
            "may": 5, "june": 6, "july": 7, "august": 8,
            "september": 9, "october": 10, "november": 11, "december": 12,
            "jan": 1, "feb": 2, "mar": 3, "apr": 4,
            "jun": 6, "jul": 7, "aug": 8, "sep": 9,
            "oct": 10, "nov": 11, "dec": 12,
        }
        
        # Pattern: "13th february" or "13 feb"
        match = re.search(
            r'(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(' + '|'.join(months.keys()) + ')',
            query_lower
        )
        if match:
            day = int(match.group(1))
            month = months[match.group(2)]
            year = now.year
            try:
                target = datetime(year, month, day)
                if target.date() < now.date():
                    target = datetime(year + 1, month, day)
                return target.strftime("%Y-%m-%d")
            except ValueError:
                pass
        
        # Pattern: "february 13" or "feb 13th"
        match = re.search(
            r'(' + '|'.join(months.keys()) + r')\s+(\d{1,2})(?:st|nd|rd|th)?',
            query_lower
        )
        if match:
            month = months[match.group(1)]
            day = int(match.group(2))
            year = now.year
            try:
                target = datetime(year, month, day)
                if target.date() < now.date():
                    target = datetime(year + 1, month, day)
                return target.strftime("%Y-%m-%d")
            except ValueError:
                pass
        
        return ""

    # ════════════════════════════════════════════════════════
    # ADD EVENT
    # ════════════════════════════════════════════════════════

    def add_event(
        self,
        title: str = "",
        date: str = "",
        time_str: str = "",
        duration_hours: float = 1,
        location: str = "",
        description: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Add a new calendar event."""
        service = self._get_service()
        if not service:
            return {"error": "Google Calendar not authenticated."}

        if not title and query:
            title = query

        try:
            # Parse date/time
            if date and time_str:
                start_dt = datetime.strptime(f"{date} {time_str}", "%Y-%m-%d %H:%M")
            elif date:
                start_dt = datetime.strptime(date, "%Y-%m-%d")
            else:
                # Default: 1 hour from now
                start_dt = datetime.now() + timedelta(hours=1)

            end_dt = start_dt + timedelta(hours=duration_hours)

            event = {
                "summary": title,
                "location": location,
                "description": description,
                "start": {
                    "dateTime": start_dt.isoformat(),
                    "timeZone": self.LOCAL_TZ_NAME,
                },
                "end": {
                    "dateTime": end_dt.isoformat(),
                    "timeZone": self.LOCAL_TZ_NAME,
                },
            }

            result = service.events().insert(
                calendarId="primary", body=event
            ).execute()

            return {
                "success": True,
                "event_id": result.get("id"),
                "title": title,
                "start": start_dt.isoformat(),
                "end": end_dt.isoformat(),
                "formatted": (
                    f"Event '{title}' added on "
                    f"{start_dt.strftime('%A, %B %d at %I:%M %p')}."
                ),
            }

        except Exception as e:
            self.logger.error(f"Add event error: {e}")
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # DELETE EVENT
    # ════════════════════════════════════════════════════════

    def delete_event(
        self,
        event_id: str = "",
        previous_result: dict = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Delete a calendar event."""
        service = self._get_service()
        if not service:
            return {"error": "Not authenticated"}

        # Find event ID from context if not provided
        if not event_id:
            if previous_result and isinstance(previous_result, dict):
                events = previous_result.get("events", [])
                if events:
                    event_id = events[0].get("id", "")

            if not event_id and self._last_events:
                event_id = self._last_events[0].get("id", "")

        if not event_id:
            return {"error": "No event specified to delete."}

        try:
            service.events().delete(
                calendarId="primary", eventId=event_id
            ).execute()
            return {"success": True, "formatted": "Event deleted from your calendar."}
        except Exception as e:
            return {"error": str(e)}

    # ════════════════════════════════════════════════════════
    # CHECK CONFLICTS
    # ════════════════════════════════════════════════════════

    def check_conflicts(
        self,
        date: str = "",
        time_str: str = "",
        duration_hours: float = 1,
        **kwargs,
    ) -> Dict[str, Any]:
        """Check for scheduling conflicts at a given time."""
        events_result = self.list_events(days=7, count=50)
        if "error" in events_result:
            return events_result

        conflicts = []
        if date and time_str:
            try:
                check_start = datetime.strptime(f"{date} {time_str}", "%Y-%m-%d %H:%M")
                check_end = check_start + timedelta(hours=duration_hours)

                for event in events_result.get("events", []):
                    if event.get("is_all_day"):
                        continue

                    evt_start = self._to_local_time(event["start"]).replace(tzinfo=None)
                    evt_end = self._to_local_time(event["end"]).replace(tzinfo=None)

                    if check_start < evt_end and check_end > evt_start:
                        conflicts.append(event)
            except Exception as e:
                return {"error": str(e)}

        if conflicts:
            names = ", ".join(c["summary"] for c in conflicts)
            return {
                "has_conflict": True,
                "conflicts": conflicts,
                "formatted": f"Conflict detected with: {names}",
            }

        return {
            "has_conflict": False,
            "formatted": "No scheduling conflicts found.",
        }