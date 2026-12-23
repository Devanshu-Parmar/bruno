"""
BRUNO — Reminder Tool
Local reminders with persistent storage and background timer alerts.
"""

import json
import re
import uuid
import threading
import time as time_module
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Callable
from pathlib import Path

from config import settings
from config.logging_config import get_logger
from tools.base_tool import BaseTool

logger = get_logger("tools.reminder")


class ReminderTool(BaseTool):
    name = "reminder"
    description = "Set, list, edit, and delete reminders with timed alerts."
    category = "productivity"
    actions = {
        "set_reminder": "Set a new reminder",
        "list_reminders": "List all active reminders",
        "delete_reminder": "Delete a reminder",
        "check_due": "Check for due reminders",
    }

    def __init__(self):
        super().__init__()
        self._reminders_file = Path(settings.BRUNO_DATA_DIR) / "reminders.json"
        self._reminders: List[Dict] = []
        self._timer_thread: Optional[threading.Thread] = None
        self._running = False
        self._on_reminder_due: Optional[Callable] = None

    async def initialize(self):
        self._load()
        self._start_checker()
        self._initialized = True

    def set_on_due_callback(self, callback: Callable):
        """Set callback for when a reminder is due. callback(reminder_dict)"""
        self._on_reminder_due = callback

    # ════════════════════════════════════════════════════════
    # PERSISTENCE
    # ════════════════════════════════════════════════════════

    def _load(self):
        self._reminders_file.parent.mkdir(parents=True, exist_ok=True)
        if self._reminders_file.exists():
            try:
                with open(self._reminders_file, "r", encoding="utf-8") as f:
                    self._reminders = json.load(f)
            except Exception:
                self._reminders = []

    def _save(self):
        try:
            with open(self._reminders_file, "w", encoding="utf-8") as f:
                json.dump(self._reminders, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save reminders: {e}")

    # ════════════════════════════════════════════════════════
    # BACKGROUND CHECKER
    # ════════════════════════════════════════════════════════

    def _start_checker(self):
        """Start background thread that checks for due reminders every 15 seconds."""
        if self._running:
            return
        self._running = True
        self._timer_thread = threading.Thread(
            target=self._checker_loop, daemon=True
        )
        self._timer_thread.start()
        logger.info("Reminder checker started (checking every 15s)")

    def _checker_loop(self):
        """Background loop that checks for due reminders."""
        while self._running:
            try:
                self._check_and_notify()
            except Exception as e:
                logger.error(f"Reminder checker error: {e}")
            time_module.sleep(15)  # Check every 15 seconds

    def _check_and_notify(self):
        """Check for due reminders and notify."""
        now = datetime.now()
        notified = False

        for r in self._reminders:
            if r.get("completed") or r.get("notified"):
                continue
            try:
                remind_at = datetime.fromisoformat(r["remind_at"])
                if remind_at <= now:
                    # Mark as notified
                    r["notified"] = True
                    r["completed"] = True
                    notified = True

                    reminder_text = r.get("text", "Reminder!")
                    logger.info(f"⏰ REMINDER DUE: {reminder_text}")

                    # Print to console (works in CLI mode)
                    print(f"\n⏰ REMINDER: {reminder_text}")
                    print(f"   (Set for {remind_at.strftime('%I:%M %p')})\n")

                    # Call callback if set
                    if self._on_reminder_due:
                        try:
                            self._on_reminder_due(r)
                        except Exception as e:
                            logger.error(f"Reminder callback error: {e}")

            except Exception:
                pass

        if notified:
            self._save()

    def stop_checker(self):
        """Stop the background checker."""
        self._running = False

    # ════════════════════════════════════════════════════════
    # TIME PARSING
    # ════════════════════════════════════════════════════════

    def _parse_time(self, text: str) -> datetime:
        """
        Parse natural language time expressions.

        Handles:
        - "5pm", "5:30 pm", "17:00", "5 pm"
        - "at 5pm", "at 5:30 pm"
        - "in 10 minutes", "in 2 hours"
        - "tomorrow at 3pm", "tomorrow 3pm"
        - "tomorrow morning/afternoon/evening"
        """
        text = text.lower().strip()
        now = datetime.now()

        # ─── "in X minutes/hours" ───
        in_match = re.search(r'in\s+(\d+)\s*(min|minute|minutes|hour|hours|hr|hrs)', text)
        if in_match:
            amount = int(in_match.group(1))
            unit = in_match.group(2)
            if "min" in unit:
                return now + timedelta(minutes=amount)
            else:
                return now + timedelta(hours=amount)

        # ─── Check for "tomorrow" ───
        base_date = now.date()
        if "tomorrow" in text:
            base_date = (now + timedelta(days=1)).date()
            text = text.replace("tomorrow", "").strip()

            # Handle "tomorrow morning/afternoon/evening" without specific time
            if not re.search(r'\d', text):
                if "morning" in text:
                    return datetime.combine(base_date, datetime.strptime("09:00", "%H:%M").time())
                elif "afternoon" in text:
                    return datetime.combine(base_date, datetime.strptime("14:00", "%H:%M").time())
                elif "evening" in text or "night" in text:
                    return datetime.combine(base_date, datetime.strptime("19:00", "%H:%M").time())
                else:
                    return datetime.combine(base_date, datetime.strptime("09:00", "%H:%M").time())

        # ─── Check for "today" ───
        if "today" in text:
            text = text.replace("today", "").strip()

        # ─── Remove "at" prefix ───
        text = re.sub(r'^at\s+', '', text).strip()

        # ─── Parse time from remaining text ───
        time_patterns = [
            # "5:30 pm", "5:30pm", "05:30 PM"
            (r'(\d{1,2}):(\d{2})\s*(am|pm)', lambda m: (
                int(m.group(1)) % 12 + (12 if m.group(3) == 'pm' else 0),
                int(m.group(2))
            )),
            # "5 30 pm", "11 58 am"
            (r'(\d{1,2})\s+(\d{2})\s*(am|pm)', lambda m: (
                int(m.group(1)) % 12 + (12 if m.group(3) == 'pm' else 0),
                int(m.group(2))
            )),
            # "5pm", "5 pm", "11am"
            (r'(\d{1,2})\s*(am|pm)', lambda m: (
                int(m.group(1)) % 12 + (12 if m.group(2) == 'pm' else 0),
                0
            )),
            # "17:00", "9:30" (24-hour, no am/pm)
            (r'(\d{1,2}):(\d{2})(?!\s*[ap])', lambda m: (
                int(m.group(1)),
                int(m.group(2))
            )),
        ]

        for pattern, extractor in time_patterns:
            match = re.search(pattern, text)
            if match:
                hour, minute = extractor(match)

                # Clamp to valid range
                hour = max(0, min(23, hour))
                minute = max(0, min(59, minute))

                result = datetime.combine(
                    base_date,
                    datetime.strptime(f"{hour}:{minute:02d}", "%H:%M").time(),
                )

                # If the time is in the past today, assume tomorrow
                if result <= now and base_date == now.date():
                    result += timedelta(days=1)

                return result

        # ─── FALLBACK: No time pattern matched → 1 hour from now ───
        return now + timedelta(hours=1)

        # ─── Fallback: 1 hour from now ───
        return now + timedelta(hours=1)

    def _extract_reminder_parts(self, query: str) -> tuple:
        """
        Extract reminder text and time from natural language.

        Handles ALL orderings:
        - "remind me to drink water at 4 pm"      → ("drink water", "at 4 pm")
        - "remind me at 4 pm to drink water"       → ("drink water", "at 4 pm")
        - "remind me in 10 minutes to call mom"    → ("call mom", "in 10 minutes")
        - "remind me to call mom in 10 minutes"    → ("call mom", "in 10 minutes")
        - "remind me tomorrow at 3pm to buy milk"  → ("buy milk", "tomorrow at 3pm")
        - "remind me to buy milk tomorrow at 3pm"  → ("buy milk", "tomorrow at 3pm")
        """
        query_lower = query.lower().strip()

        # ─── STEP 1: Remove command prefixes ───
        for prefix in [
            "remind me to ", "remind me about ", "remind me that ",
            "set a reminder to ", "set a reminder for ", "set a reminder ",
            "set reminder to ", "set reminder for ", "set reminder ",
            "reminder to ", "reminder for ", "reminder ",
            "don't forget to ", "don't let me forget to ",
            "remind me ",  # keep this LAST (shortest match)
        ]:
            if query_lower.startswith(prefix):
                query_lower = query_lower[len(prefix):]
                break

        # ─── STEP 2: Find time expressions anywhere in the string ───
        time_patterns = [
            # "at 4 pm", "at 5:30 pm", "at 17:00"
            r'(?:^|\s)(at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)',
            # "in 10 minutes", "in 2 hours", "in 1 hr"
            r'(?:^|\s)(in\s+\d+\s*(?:min(?:ute)?s?|hours?|hrs?))',
            # "tomorrow at 3pm", "tomorrow at 3:30 pm"
            r'(?:^|\s)(tomorrow\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm)?)',
            # "tomorrow morning/afternoon/evening"
            r'(?:^|\s)(tomorrow\s+(?:morning|afternoon|evening|night))',
            # "tomorrow" alone
            r'(?:^|\s)(tomorrow)',
            # "today at 3pm"
            r'(?:^|\s)(today\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)',
            # Bare time: "4pm", "5:30pm", "4 pm", "17:00"
            r'(?:^|\s)(\d{1,2}(?::\d{2})?\s*(?:am|pm))',
            r'(?:^|\s)(\d{1,2}:\d{2})(?:\s|$)',
        ]

        time_part = ""
        text_part = query_lower

        for pattern in time_patterns:
            match = re.search(pattern, query_lower)
            if match:
                time_part = match.group(1).strip()
                # Remove the time from the text
                text_part = query_lower[:match.start(1)] + query_lower[match.end(1):]
                break

        # ─── STEP 3: Clean up the text part ───
        # Remove connecting words left over
        text_part = text_part.strip()
        for connector in [
            "to ", "that ", "about ", "for ",
        ]:
            if text_part.startswith(connector):
                text_part = text_part[len(connector):]
            if text_part.endswith(" to"):
                text_part = text_part[:-3]
            if text_part.endswith(" about"):
                text_part = text_part[:-6]
            if text_part.endswith(" for"):
                text_part = text_part[:-4]

        # Remove double spaces
        text_part = re.sub(r'\s+', ' ', text_part).strip()

        # ─── STEP 4: Fallback ───
        if not text_part and time_part:
            text_part = "Reminder"
        if not text_part and not time_part:
            text_part = query_lower
            time_part = ""

        return text_part, time_part
    # ════════════════════════════════════════════════════════
    # ACTIONS
    # ════════════════════════════════════════════════════════

    def set_reminder(
        self,
        text: str = "",
        time_str: str = "",
        minutes: int = 0,
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Set a new reminder."""
        # Parse from query if text not provided
        if not text and query:
            text, parsed_time = self._extract_reminder_parts(query)
            if not time_str:
                time_str = parsed_time

        if not text:
            return {"error": "No reminder text provided. Example: 'remind me to call mom at 5pm'"}

        # Calculate reminder time
        if minutes > 0:
            remind_at = datetime.now() + timedelta(minutes=minutes)
        elif time_str:
            remind_at = self._parse_time(time_str)
        else:
            remind_at = datetime.now() + timedelta(hours=1)

        reminder = {
            "id": uuid.uuid4().hex[:8],
            "text": text,
            "remind_at": remind_at.isoformat(),
            "created_at": datetime.now().isoformat(),
            "completed": False,
            "notified": False,
        }

        self._reminders.append(reminder)
        self._save()

        # Calculate time until reminder
        diff = remind_at - datetime.now()
        if diff.total_seconds() < 60:
            time_until = f"{int(diff.total_seconds())} seconds"
        elif diff.total_seconds() < 3600:
            time_until = f"{int(diff.total_seconds() / 60)} minutes"
        else:
            hours = diff.total_seconds() / 3600
            time_until = f"{hours:.1f} hours"

        logger.info(f"Reminder set: '{text}' at {remind_at.strftime('%I:%M %p')} ({time_until} from now)")

        return {
            "success": True,
            "reminder_id": reminder["id"],
            "text": text,
            "remind_at": remind_at.isoformat(),
            "time_display": remind_at.strftime("%I:%M %p, %b %d"),
            "time_until": time_until,
            "formatted": (
                f"Reminder set: '{text}' at {remind_at.strftime('%I:%M %p')}. "
                f"I'll notify you in {time_until}."
            ),
        }

    def list_reminders(self, **kwargs) -> Dict[str, Any]:
        """List all active reminders."""
        self._load()  # Refresh from file
        active = [r for r in self._reminders if not r.get("completed")]

        if not active:
            return {"reminders": [], "formatted": "No active reminders."}

        lines = ["Your reminders:"]
        for r in active:
            try:
                dt = datetime.fromisoformat(r["remind_at"])
                time_str = dt.strftime("%I:%M %p, %b %d")
                # Show if overdue
                if dt <= datetime.now():
                    time_str += " ⚠️ OVERDUE"
            except Exception:
                time_str = r.get("remind_at", "unknown")
            lines.append(f"  • [{r['id']}] {r['text']} — {time_str}")

        return {
            "reminders": active,
            "count": len(active),
            "formatted": "\n".join(lines),
        }

    def delete_reminder(
        self, reminder_id: str = "", text: str = "",
        previous_result: dict = None, **kwargs
    ) -> Dict[str, Any]:
        """Delete a reminder by ID or text match."""
        self._load()

        if not reminder_id and text:
            # Find by text match
            for r in self._reminders:
                if text.lower() in r.get("text", "").lower():
                    reminder_id = r["id"]
                    break

        if not reminder_id and previous_result:
            reminders = previous_result.get("reminders", [])
            if reminders:
                reminder_id = reminders[0].get("id", "")

        if not reminder_id:
            return {"error": "No reminder specified. Use 'show my reminders' first."}

        removed_text = ""
        for r in self._reminders:
            if r["id"] == reminder_id:
                removed_text = r.get("text", "")
                break

        self._reminders = [
            r for r in self._reminders if r["id"] != reminder_id
        ]
        self._save()

        return {
            "success": True,
            "formatted": f"Reminder '{removed_text}' deleted." if removed_text else "Reminder deleted.",
        }

    def check_due(self, **kwargs) -> Dict[str, Any]:
        """Check for reminders that are due now."""
        self._load()
        now = datetime.now()
        due = []

        for r in self._reminders:
            if r.get("completed") or r.get("notified"):
                continue
            try:
                remind_at = datetime.fromisoformat(r["remind_at"])
                if remind_at <= now:
                    due.append(r)
                    r["completed"] = True
                    r["notified"] = True
            except Exception:
                pass

        if due:
            self._save()

        if not due:
            return {"due": [], "formatted": "No reminders due right now."}

        lines = ["⏰ Reminders due:"]
        for r in due:
            lines.append(f"  • {r['text']}")

        return {
            "due": due,
            "count": len(due),
            "formatted": "\n".join(lines),
        }