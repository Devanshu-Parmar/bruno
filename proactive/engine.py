"""
BRUNO — Proactive Engine
Background scheduler that monitors events and generates autonomous suggestions.
Runs alongside the main loop, periodically checking for action items.
"""

import asyncio
import time
from typing import Optional, List, Dict, Any, Callable
from datetime import datetime

from config import settings
from config.logging_config import get_logger

logger = get_logger("proactive.engine")


class ProactiveEngine:
    """
    Background engine that proactively monitors and suggests actions.
    
    Monitors:
    - Email inbox for action items
    - Calendar for upcoming events & conflicts
    - Reminders that are due
    - Birthdays today
    
    When something is found, it fires a callback to notify the user.
    """

    def __init__(self, brain=None, tool_registry=None):
        self.brain = brain
        self.tool_registry = tool_registry
        self._running = False
        self._tasks: List[asyncio.Task] = []
        self._notification_callback: Optional[Callable] = None
        self._suggestion_queue: asyncio.Queue = asyncio.Queue()
        self._last_checks: Dict[str, float] = {}

        logger.info("ProactiveEngine created")

    def set_notification_callback(self, callback: Callable):
        """
        Set callback for when a proactive suggestion is generated.
        callback(message: str, priority: str, action: dict)
        """
        self._notification_callback = callback

    async def start(self):
        """Start all background monitors."""
        if not settings.proactive.enabled:
            logger.info("Proactive engine disabled in settings")
            return

        self._running = True
        logger.info("Starting proactive engine...")

        # Launch monitor tasks
        self._tasks = [
            asyncio.create_task(self._reminder_monitor_loop()),
            asyncio.create_task(self._calendar_monitor_loop()),
            asyncio.create_task(self._email_monitor_loop()),
            asyncio.create_task(self._birthday_monitor_loop()),
            asyncio.create_task(self._suggestion_processor()),
        ]

        logger.info(f"Proactive engine started with {len(self._tasks)} monitors")

    async def stop(self):
        """Stop all background monitors."""
        self._running = False
        for task in self._tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._tasks.clear()
        logger.info("Proactive engine stopped")

    # ════════════════════════════════════════════════════════
    # MONITOR LOOPS
    # ════════════════════════════════════════════════════════

    async def _reminder_monitor_loop(self):
        """Check for due reminders every 30 seconds."""
        interval = settings.proactive.reminder_check_interval_seconds
        logger.info(f"Reminder monitor started (interval={interval}s)")

        while self._running:
            try:
                await self._check_reminders()
            except Exception as e:
                logger.error(f"Reminder check error: {e}")

            await asyncio.sleep(interval)

    async def _calendar_monitor_loop(self):
        """Check calendar for upcoming events every 10 minutes."""
        interval = settings.proactive.calendar_check_interval_minutes * 60
        logger.info(f"Calendar monitor started (interval={interval}s)")

        while self._running:
            try:
                await self._check_calendar()
            except Exception as e:
                logger.error(f"Calendar check error: {e}")

            await asyncio.sleep(interval)

    async def _email_monitor_loop(self):
        """Check email for new messages every 5 minutes."""
        interval = settings.proactive.email_check_interval_minutes * 60
        logger.info(f"Email monitor started (interval={interval}s)")

        while self._running:
            try:
                await self._check_emails()
            except Exception as e:
                logger.error(f"Email check error: {e}")

            await asyncio.sleep(interval)

    async def _birthday_monitor_loop(self):
        """Check birthdays once per hour."""
        logger.info("Birthday monitor started (interval=3600s)")
        last_check_date = ""

        while self._running:
            today = datetime.now().strftime("%Y-%m-%d")
            current_hour = datetime.now().hour

            # Only check once per day, at the configured hour
            if (
                today != last_check_date
                and current_hour >= settings.proactive.birthday_check_hour
            ):
                try:
                    await self._check_birthdays()
                    last_check_date = today
                except Exception as e:
                    logger.error(f"Birthday check error: {e}")

            await asyncio.sleep(3600)  # Check every hour

    async def _suggestion_processor(self):
        """Process queued suggestions and deliver via callback."""
        while self._running:
            try:
                suggestion = await asyncio.wait_for(
                    self._suggestion_queue.get(), timeout=5.0
                )
                await self._deliver_suggestion(suggestion)
            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"Suggestion processor error: {e}")

    # ════════════════════════════════════════════════════════
    # CHECK FUNCTIONS
    # ════════════════════════════════════════════════════════

    async def _check_reminders(self):
        """Check for due reminders."""
        if not self.tool_registry:
            return

        reminder_tool = self.tool_registry.get_tool("reminder")
        if not reminder_tool:
            return

        try:
            result = reminder_tool.check_due()
            due = result.get("due", [])

            for reminder in due:
                await self._suggestion_queue.put({
                    "type": "reminder",
                    "priority": "high",
                    "message": f"⏰ Reminder: {reminder.get('text', 'You have a reminder')}",
                    "data": reminder,
                    "action": None,
                })
        except Exception as e:
            logger.debug(f"Reminder check failed: {e}")

    async def _check_calendar(self):
        """Check for upcoming events and conflicts."""
        if not self.tool_registry:
            return

        calendar_tool = self.tool_registry.get_tool("calendar")
        if not calendar_tool:
            return

        try:
            result = calendar_tool.list_events(days=1, count=5)
            events = result.get("events", [])

            for event in events:
                try:
                    event_time = datetime.fromisoformat(
                        event["start"].replace("Z", "+00:00")
                    ).replace(tzinfo=None)
                    now = datetime.now()
                    minutes_until = (event_time - now).total_seconds() / 60

                    # Alert 15 minutes before
                    if 10 <= minutes_until <= 20:
                        check_key = f"calendar_{event['id']}"
                        if check_key not in self._last_checks:
                            self._last_checks[check_key] = time.time()
                            await self._suggestion_queue.put({
                                "type": "calendar",
                                "priority": "high",
                                "message": (
                                    f"📅 Upcoming in {int(minutes_until)} minutes: "
                                    f"{event.get('summary', 'Event')}"
                                ),
                                "data": event,
                                "action": None,
                            })
                except (ValueError, KeyError):
                    pass

        except Exception as e:
            logger.debug(f"Calendar check failed: {e}")

    async def _check_emails(self):
        """Check for new unread emails."""
        if not self.tool_registry:
            return

        gmail_tool = self.tool_registry.get_tool("gmail")
        if not gmail_tool:
            return

        try:
            result = gmail_tool.read_emails(count=3, unread_only=True)
            emails = result.get("emails", [])

            if emails:
                count = len(emails)
                first = emails[0]
                check_key = f"email_{first.get('id', '')}"

                if check_key not in self._last_checks:
                    self._last_checks[check_key] = time.time()
                    message = f"📧 You have {count} unread email{'s' if count > 1 else ''}."
                    if count == 1:
                        message += f" From {first.get('from', 'unknown')}: {first.get('subject', 'No subject')}"

                    await self._suggestion_queue.put({
                        "type": "email",
                        "priority": "medium",
                        "message": message,
                        "data": {"count": count, "latest": first},
                        "action": {"tool": "gmail", "action": "summarize_emails"},
                    })

        except Exception as e:
            logger.debug(f"Email check failed: {e}")

    async def _check_birthdays(self):
        """Check for birthdays today."""
        if not self.tool_registry:
            return

        birthday_tool = self.tool_registry.get_tool("birthday")
        if not birthday_tool:
            return

        try:
            result = birthday_tool.check_today()
            birthdays = result.get("birthdays_today", [])

            for b in birthdays:
                await self._suggestion_queue.put({
                    "type": "birthday",
                    "priority": "medium",
                    "message": f"🎂 It's {b['name']}'s birthday today! Want me to send a wish?",
                    "data": b,
                    "action": {
                        "tool": "birthday",
                        "action": "generate_wish",
                        "params": {"name": b["name"]},
                    },
                })

        except Exception as e:
            logger.debug(f"Birthday check failed: {e}")

    # ════════════════════════════════════════════════════════
    # DELIVERY
    # ════════════════════════════════════════════════════════

    async def _deliver_suggestion(self, suggestion: Dict[str, Any]):
        """Deliver a suggestion to the user via callback."""
        message = suggestion.get("message", "")
        priority = suggestion.get("priority", "low")

        logger.info(f"Proactive suggestion [{priority}]: {message}")

        if self._notification_callback:
            try:
                if asyncio.iscoroutinefunction(self._notification_callback):
                    await self._notification_callback(
                        message, priority, suggestion.get("action")
                    )
                else:
                    self._notification_callback(
                        message, priority, suggestion.get("action")
                    )
            except Exception as e:
                logger.error(f"Notification callback error: {e}")

    # ════════════════════════════════════════════════════════
    # MANUAL TRIGGERS
    # ════════════════════════════════════════════════════════

    async def check_all_now(self) -> List[Dict[str, Any]]:
        """Run all checks immediately and return suggestions."""
        suggestions = []

        await self._check_reminders()
        await self._check_calendar()
        await self._check_emails()
        await self._check_birthdays()

        # Drain the queue
        while not self._suggestion_queue.empty():
            try:
                s = self._suggestion_queue.get_nowait()
                suggestions.append(s)
            except asyncio.QueueEmpty:
                break

        return suggestions

    def get_status(self) -> Dict[str, Any]:
        return {
            "running": self._running,
            "enabled": settings.proactive.enabled,
            "active_monitors": len(self._tasks),
            "pending_suggestions": self._suggestion_queue.qsize(),
        }