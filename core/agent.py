"""
BRUNO — Agent Core
The central Think → Plan → Act → Verify → Respond loop.
Orchestrates reasoning, planning, execution, and response generation.
Now with multi-turn email reply flow using LLM for draft generation.
"""

import re
import json
import asyncio
import time
from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger
from core.llm.model_manager import ModelManager
from core.router import Router
from core.reasoning.chain_of_thought import ChainOfThought
from core.reasoning.tool_selector import ToolSelector
from core.planner import Planner, ExecutionPlan
from core.executor import Executor
from proactive.trip_planner import TripPlanner

logger = get_logger("core.agent")


class AgentResponse:
    """Structured response from the agent."""

    def __init__(
        self,
        text: str,
        intent: str = "conversation",
        tool_results: Optional[List[Dict]] = None,
        plan: Optional[ExecutionPlan] = None,
        needs_confirmation: bool = False,
        confirmation_message: str = "",
        confidence: float = 0.8,
        elapsed: float = 0.0,
    ):
        self.text = text
        self.intent = intent
        self.tool_results = tool_results or []
        self.plan = plan
        self.needs_confirmation = needs_confirmation
        self.confirmation_message = confirmation_message
        self.confidence = confidence
        self.elapsed = elapsed

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "intent": self.intent,
            "tool_results": self.tool_results,
            "needs_confirmation": self.needs_confirmation,
            "confirmation_message": self.confirmation_message,
            "confidence": self.confidence,
            "elapsed": self.elapsed,
        }


class Agent:
    """
    BRUNO's Agent — The core intelligence loop.
    
    Flow:
    1. THINK: Classify intent, retrieve memories, reason about request
    2. PLAN: Create an execution plan (tool calls, order, dependencies)
    3. ACT: Execute the plan step by step
    4. VERIFY: Check results, handle errors
    5. RESPOND: Generate natural language response
    
    Special flows:
    - Email Reply: Multi-turn conversational flow
      (read email → ask user intent → draft reply → confirm → send)
    """

    def __init__(
        self,
        model_manager: Optional[ModelManager] = None,
        tool_registry=None,
        memory_manager=None,
    ):
        # ─── CORE COMPONENTS ───
        self.llm = model_manager or ModelManager()
        self.tool_registry = tool_registry
        self.memory = memory_manager

        # ─── REASONING COMPONENTS ───
        self.router = Router(model_manager=self.llm)
        self.chain_of_thought = ChainOfThought(model_manager=self.llm)
        self.chain_of_thought.set_tool_registry(tool_registry)
        self.tool_selector = ToolSelector(
            model_manager=self.llm,
            tool_registry=tool_registry,
        )
        self.planner = Planner(model_manager=self.llm)
        self.executor = Executor(tool_registry=tool_registry)

        # ─── STATE ───
        self._conversation_history: List[Dict[str, str]] = []
        self._pending_plan: Optional[ExecutionPlan] = None
        self._confirmation_callback = None

        # ─── TOOL RESULT MEMORY ───
        self._last_tool_results: Dict[str, Any] = {}
        self._last_tool_name: str = ""
        self._last_tool_action: str = ""
        self._last_intent: str = ""
        self._tool_result_history: List[Dict[str, Any]] = []

        # ─── EMAIL REPLY FLOW STATE ───
        # States: None → "awaiting_user_intent" → "awaiting_confirmation" → None
        self._pending_reply: Optional[Dict[str, Any]] = None

        # ─── CALENDAR FLOW STATE ───
        self._pending_calendar_event: Optional[Dict[str, Any]] = None
        self._pending_calendar_delete: str = ""
        self._pending_calendar_delete_name: str = ""
        self._pending_calendar_move: Optional[Dict[str, Any]] = None
        self._pending_email_compose: Optional[Dict[str, Any]] = None

        # ─── TRIP PLANNING STATE ───
        self._trip_planner = None
        self._pending_trip_conflicts = False

        logger.info("Agent initialized")

    def set_confirmation_callback(self, callback):
        """Set callback for user confirmations."""
        self._confirmation_callback = callback
        self.executor.set_confirmation_callback(callback)

    # ════════════════════════════════════════════════════════
    # TOOL RESULT MEMORY
    # ════════════════════════════════════════════════════════

    def _store_tool_results(
        self, tool_name: str, action: str, intent: str,
        execution_result: Dict[str, Any],
    ):
        """Store tool execution results for follow-up commands."""
        self._last_tool_name = tool_name
        self._last_tool_action = action
        self._last_intent = intent

        results = execution_result.get("results", [])
        combined_data = {}
        for r in results:
            if r.get("success") and r.get("result"):
                result_data = r["result"]
                if isinstance(result_data, dict):
                    combined_data.update(result_data)
                else:
                    combined_data["raw_result"] = result_data

        self._last_tool_results = combined_data

        self._tool_result_history.append({
            "tool": tool_name, "action": action,
            "intent": intent, "data": combined_data,
            "timestamp": time.time(),
        })
        if len(self._tool_result_history) > 5:
            self._tool_result_history = self._tool_result_history[-5:]

        logger.debug(f"Stored tool results: {tool_name}.{action}")

    def _get_previous_context(self) -> str:
        """Build context string from previous tool results."""
        if not self._last_tool_results:
            return ""

        context_parts = [
            f"Previous action: {self._last_tool_name}.{self._last_tool_action}",
            "Previous results data:",
        ]

        data = self._last_tool_results

        if "emails" in data:
            emails = data["emails"]
            context_parts.append(f"  Found {len(emails)} emails:")
            for i, email in enumerate(emails, 1):
                context_parts.append(
                    f"  {i}. ID: {email.get('id', '?')}"
                    f" | From: {email.get('from', '?')}"
                    f" | Subject: {email.get('subject', '?')}"
                    f" | Unread: {email.get('unread', False)}"
                )
        elif "events" in data:
            events = data["events"]
            context_parts.append(f"  Found {len(events)} events:")
            for i, event in enumerate(events, 1):
                context_parts.append(
                    f"  {i}. ID: {event.get('id', '?')}"
                    f" | Title: {event.get('summary', '?')}"
                )
        elif "formatted" in data:
            context_parts.append(f"  Result: {data['formatted'][:500]}")
        else:
            for key, value in data.items():
                if key in ("raw_result", "html", "body"):
                    continue
                val_str = str(value)[:200]
                context_parts.append(f"  {key}: {val_str}")

        return "\n".join(context_parts)

    def _get_previous_results_for_tool(self) -> Dict[str, Any]:
        """Get previous tool results for passing to tools."""
        return self._last_tool_results

    # ════════════════════════════════════════════════════════
    # EMAIL REPLY FLOW (Multi-turn)
    # ════════════════════════════════════════════════════════

    def _is_reply_request(self, user_input: str, intent: str) -> bool:
        """Check if the user wants to reply to an email."""
        input_lower = user_input.lower()
        reply_keywords = [
            "reply", "respond to", "respond", "write back",
            "answer the", "answer that", "reply to",
        ]
        email_keywords = ["email", "mail", "it", "that", "them", "the"]

        has_reply = any(k in input_lower for k in reply_keywords)
        has_email = any(k in input_lower for k in email_keywords)

        return has_reply and (has_email or intent == "email")
    
    # ════════════════════════════════════════════════════════
    # CALENDAR SMART FLOW
    # ════════════════════════════════════════════════════════

    def _is_calendar_add_request(self, user_input: str) -> bool:
        """Check if user wants to add a calendar event with natural language."""
        input_lower = user_input.lower()

        # ─── EXCLUDE NON-CALENDAR INTENTS (check FIRST) ───
        exclude_keywords = [
            # Documents
            "pdf", "document", "doc ", "docx", "word doc", "word file",
            "excel", "spreadsheet", "xlsx", "sheet",
            "powerpoint", "pptx", "presentation", "slides",
            "report", "letter", "resume", "cv",
            # Music
            "play", "song", "music", "track", "album", "playlist",
            # Other
            "email", "mail", "recipe", "code", "script", "function",
            "programming", "reminder", "news",
        ]
        if any(k in input_lower for k in exclude_keywords):
            return False

        add_keywords = [
            "add", "create", "schedule", "book", "set up", "block",
            "new event", "new meeting", "put on", "mark",
        ]
        calendar_keywords = [
            "calendar", "calender", "schedule", "event", "meeting",
            "appointment", "call", "lunch", "dinner", "breakfast",
            "dentist", "doctor", "interview", "class",
        ]
        time_keywords = [
            "today", "tomorrow", "monday", "tuesday", "wednesday",
            "thursday", "friday", "saturday", "sunday",
            "next week", "this week", "next month",
            "morning", "afternoon", "evening", "night",
        ]

        has_add = any(k in input_lower for k in add_keywords)
        has_calendar = any(k in input_lower for k in calendar_keywords)
        has_time = any(k in input_lower for k in time_keywords)

        return has_add and (has_calendar or has_time)

    def _is_calendar_delete_request(self, user_input: str) -> bool:
        """Check if user wants to delete/cancel a calendar event."""
        input_lower = user_input.lower()

        # Exclude document requests
        document_keywords = [
            "pdf", "document", "doc ", "docx", "word", "excel",
            "spreadsheet", "powerpoint", "pptx", "presentation", "slides",
        ]
        if any(k in input_lower for k in document_keywords):
            return False

        delete_keywords = [
            "cancel", "delete", "remove", "drop", "clear",
            "cancel the", "delete the", "remove the",
        ]
        return any(k in input_lower for k in delete_keywords) and (
            any(k in input_lower for k in [
                "event", "meeting", "appointment", "calendar",
                "calender", "it", "that", "the",
            ]) or self._last_tool_name == "calendar"
        )

    def _is_calendar_move_request(self, user_input: str) -> bool:
        """Check if user wants to reschedule an event."""
        input_lower = user_input.lower()

        # ─── EXCLUDE NON-CALENDAR INTENTS ───
        exclude_keywords = [
            # Documents
            "pdf", "document", "docx", "word", "excel", "spreadsheet",
            "powerpoint", "pptx", "presentation", "slides",
            # Music
            "play", "song", "music", "track", "album", "playlist",
            "listen", "spotify",
            # Other
            "recipe", "cook", "code", "email", "mail", "weather",
            "remind", "news", "calculate",
        ]
        if any(k in input_lower for k in exclude_keywords):
            return False

        # Must have move keyword as WHOLE WORD (not substring like "changes")
        import re
        move_patterns = [
            r"\bmove\b", r"\breschedule\b", r"\bshift\b", r"\bpush\b",
            r"\bchange\s+the\b", r"\bchange\s+to\b", r"\bchange\s+it\b",
            r"\bmove\s+the\b", r"\bmove\s+it\b", r"\bmove\s+to\b",
            r"\breschedule\s+the\b", r"\bpush\s+to\b", r"\bshift\s+to\b",
        ]
        has_move = any(re.search(p, input_lower) for p in move_patterns)
        if not has_move:
            return False

        # Must also reference calendar context
        calendar_context = [
            "event", "meeting", "appointment", "calendar", "calender",
        ]
        has_context = (
            any(k in input_lower for k in calendar_context)
            or self._last_tool_name == "calendar"
        )

        return has_context

        # Must also reference an event/meeting/calendar context
        calendar_context = [
            "event", "meeting", "appointment", "calendar", "calender",
            "it", "that", "the",
        ]
        has_context = (
            any(k in input_lower for k in calendar_context)
            or self._last_tool_name == "calendar"
        )

        return has_move and has_context
    
    def _fuzzy_match_music_command(self, text: str) -> Optional[str]:
        """
        Fuzzy-match short text to music playback commands.
        Handles typos like 'nextr' → 'next', 'paus' → 'pause', etc.
        Only used when last tool was music and input is short.
        
        Returns the music action name or None.
        """
        text = text.strip().lower()

        # ── EXACT MATCHES (already handled elsewhere but just in case) ──
        exact_map = {
            "next": "next_track",
            "skip": "next_track",
            "forward": "next_track",
            "prev": "previous_track",
            "previous": "previous_track",
            "back": "previous_track",
            "pause": "pause_music",
            "stop": "pause_music",
            "resume": "resume_music",
            "unpause": "resume_music",
            "continue": "resume_music",
            "shuffle": "toggle_shuffle",
            "repeat": "toggle_repeat",
            "loop": "toggle_repeat",
            "playing": "current_track",
            "current": "current_track",
        }
        if text in exact_map:
            return exact_map[text]

        # ── Multi-word exact ──
        multi_exact = {
            "next song": "next_track",
            "next track": "next_track",
            "skip song": "next_track",
            "skip track": "next_track",
            "previous song": "previous_track",
            "previous track": "previous_track",
            "prev song": "previous_track",
            "go back": "previous_track",
            "whats playing": "current_track",
            "now playing": "current_track",
            "shuffle on": "toggle_shuffle",
            "shuffle off": "toggle_shuffle",
            "repeat on": "toggle_repeat",
            "repeat off": "toggle_repeat",
        }
        if text in multi_exact:
            return multi_exact[text]

        # ── FUZZY MATCHING: Handle typos ──
        # Map of (canonical word → action) with minimum prefix length
        fuzzy_commands = {
            "next": ("next_track", 3),       # "nex", "nexr", "nextr", "nect"
            "skip": ("next_track", 3),       # "ski", "skp", "skipp"
            "prev": ("previous_track", 3),   # "pre", "prv", "prevs"
            "previous": ("previous_track", 4),
            "back": ("previous_track", 3),
            "pause": ("pause_music", 3),     # "pau", "paus", "pausse"
            "stop": ("pause_music", 3),
            "resume": ("resume_music", 4),   # "resu", "resum", "resumee"
            "unpause": ("resume_music", 4),
            "continue": ("resume_music", 4),
            "shuffle": ("toggle_shuffle", 4),
            "repeat": ("toggle_repeat", 4),
            "loop": ("toggle_repeat", 3),
            "playing": ("current_track", 4),
            "current": ("current_track", 4),
            "forward": ("next_track", 4),
        }

        # For each word in input, check fuzzy match
        words = text.split()
        for word in words:
            if len(word) < 3:
                continue

            for canonical, (action, min_prefix) in fuzzy_commands.items():
                # Check if they share a common prefix
                prefix_len = 0
                for i in range(min(len(word), len(canonical))):
                    if word[i] == canonical[i]:
                        prefix_len += 1
                    else:
                        break

                if prefix_len >= min_prefix:
                    # Also check: is the word length close to canonical?
                    len_diff = abs(len(word) - len(canonical))
                    if len_diff <= 2:
                        logger.info(
                            f"Music typo correction: '{text}' → "
                            f"'{canonical}' → {action}"
                        )
                        return action

                # Also check edit distance for very short words
                if len(word) <= 6 and len(canonical) <= 8:
                    edits = self._simple_edit_distance(word, canonical)
                    if edits <= 1:
                        logger.info(
                            f"Music typo correction (edit={edits}): "
                            f"'{text}' → '{canonical}' → {action}"
                        )
                        return action

        return None

    @staticmethod
    def _simple_edit_distance(s1: str, s2: str) -> int:
        """Simple Levenshtein edit distance for short strings."""
        if len(s1) > len(s2):
            s1, s2 = s2, s1
        distances = range(len(s1) + 1)
        for i2, c2 in enumerate(s2):
            new_distances = [i2 + 1]
            for i1, c1 in enumerate(s1):
                if c1 == c2:
                    new_distances.append(distances[i1])
                else:
                    new_distances.append(1 + min((
                        distances[i1],
                        distances[i1 + 1],
                        new_distances[-1],
                    )))
            distances = new_distances
        return distances[-1]
    
    def _is_email_compose_request(self, user_input: str, intent: str) -> bool:
        """Check if the user wants to compose/send a NEW email (not reply)."""
        input_lower = user_input.lower()
        
        # Must NOT be a reply
        if self._is_reply_request(user_input, intent):
            return False
        
        compose_keywords = [
            "mail to", "email to", "send email", "send mail",
            "send a mail", "send a email", "send an email",
            "compose", "draft", "write email", "write mail",
            "mail ", "email ",  # "mail rsgaming..."
        ]
        
        # Has email address?
        has_email_addr = "@" in input_lower
        
        # Has compose keyword?
        has_compose = any(k in input_lower for k in compose_keywords)
        
        # "mail <someone>" pattern (without "read", "check" etc.)
        read_keywords = ["read", "check", "inbox", "unread", "show", "list", "search", "find"]
        has_read = any(k in input_lower for k in read_keywords)
        
        return (has_compose or has_email_addr) and not has_read and intent == "email"

    async def _handle_calendar_add(self, user_input: str) -> AgentResponse:
        """
        Use LLM to parse natural language event and add to calendar.
        
        Handles:
        - "lunch with John tomorrow at 1pm at Cafe Milano"
        - "dentist appointment on March 15 at 3pm"
        - "team meeting every Monday at 10am for 2 hours"
        """
        start_time = time.time()

        from datetime import datetime as dt, timedelta

        # Get current date/time for context
        now = dt.now()
        today_str = now.strftime("%A, %B %d, %Y")
        current_time = now.strftime("%I:%M %p")

        prompt = (
            f"You are an event parser. Extract event details from this request.\n\n"
            f"Current date: {today_str}\n"
            f"Current time: {current_time}\n"
            f"Current day: {now.strftime('%A')}\n\n"
            f"User request: \"{user_input}\"\n\n"
            f"Extract and return ONLY this JSON (no other text):\n"
            f'{{\n'
            f'  "title": "event title",\n'
            f'  "date": "YYYY-MM-DD",\n'
            f'  "time": "HH:MM",\n'
            f'  "duration_hours": 1.0,\n'
            f'  "location": "location or empty string",\n'
            f'  "description": "description or empty string"\n'
            f'}}\n\n'
            f"RULES:\n"
            f"- 'tomorrow' = {(now + timedelta(days=1)).strftime('%Y-%m-%d')}\n"
            f"- 'today' = {now.strftime('%Y-%m-%d')}\n"
            f"- 'next Monday' = calculate from current date\n"
            f"- Use 24-hour time format (e.g., 13:00 for 1pm)\n"
            f"- Default duration is 1 hour if not specified\n"
            f"- If no time specified, use 09:00\n"
        )

        try:
            result = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=300,
            )

            content = result["content"].strip()

            # Parse JSON
            event_data = None
            try:
                event_data = json.loads(content)
            except json.JSONDecodeError:
                # Try extracting JSON from response
                start_idx = content.find("{")
                end_idx = content.rfind("}") + 1
                if start_idx != -1 and end_idx > start_idx:
                    try:
                        event_data = json.loads(content[start_idx:end_idx])
                    except json.JSONDecodeError:
                        pass

            if not event_data:
                return AgentResponse(
                    text="I couldn't understand the event details. Could you be more specific? "
                         "For example: 'Add a meeting tomorrow at 3pm called Team Standup'",
                    intent="calendar",
                    elapsed=time.time() - start_time,
                )

            title = event_data.get("title", "Untitled Event")
            date = event_data.get("date", now.strftime("%Y-%m-%d"))
            time_val = event_data.get("time", "09:00")
            duration = float(event_data.get("duration_hours", 1))
            location = event_data.get("location", "")
            description = event_data.get("description", "")

            # Parse for display
            try:
                event_dt = dt.strptime(f"{date} {time_val}", "%Y-%m-%d %H:%M")
                display_time = event_dt.strftime("%A, %B %d at %I:%M %p")
            except Exception:
                display_time = f"{date} at {time_val}"

            # Ask for confirmation
            confirm_msg = (
                f"I'll add this to your calendar:\n\n"
                f"📅 **{title}**\n"
                f"🕐 {display_time} ({duration}h)\n"
            )
            if location:
                confirm_msg += f"📍 {location}\n"
            if description:
                confirm_msg += f"📝 {description}\n"
            confirm_msg += f"\nShould I go ahead?"

            # Store pending calendar event
            self._pending_calendar_event = {
                "title": title,
                "date": date,
                "time_str": time_val,
                "duration_hours": duration,
                "location": location,
                "description": description,
            }

            self._add_to_history("user", user_input)
            self._add_to_history("assistant", confirm_msg)

            return AgentResponse(
                text=confirm_msg,
                intent="calendar_add",
                needs_confirmation=True,
                confidence=0.9,
                elapsed=time.time() - start_time,
            )

        except Exception as e:
            logger.error(f"Calendar add error: {e}", exc_info=True)
            self._pending_calendar_event = None
            self._add_to_history("user", user_input)
            error_msg = "I had trouble parsing that event. Could you try again?"
            self._add_to_history("assistant", error_msg)
            return AgentResponse(
                text=error_msg,
                intent="error",
                elapsed=time.time() - start_time,
            )

    async def _handle_calendar_delete(self, user_input: str) -> AgentResponse:
        """Smart delete — matches event by name/keyword from previous results."""
        start_time = time.time()

        calendar_tool = self.tool_registry.get_tool("calendar") if self.tool_registry else None
        if not calendar_tool:
            return AgentResponse(
                text="Calendar isn't available right now.",
                intent="error",
                elapsed=time.time() - start_time,
            )

        input_lower = user_input.lower()

        # Find the event to delete
        events = self._last_tool_results.get("events", [])
        if not events and hasattr(calendar_tool, '_last_events'):
            events = calendar_tool._last_events

        if not events:
            # Fetch today's events first
            result = calendar_tool.list_events(days=7)
            events = result.get("events", [])

        if not events:
            return AgentResponse(
                text="You don't have any upcoming events to delete.",
                intent="calendar",
                elapsed=time.time() - start_time,
            )

        # Match event by keyword
        matched_event = None
        for event in events:
            summary = event.get("summary", "").lower()
            for word in input_lower.split():
                if len(word) > 3 and word in summary:
                    matched_event = event
                    break
            if matched_event:
                break

        # If no keyword match, try ordinals
        if not matched_event:
            ordinals = {
                "first": 0, "1st": 0, "second": 1, "2nd": 1,
                "third": 2, "3rd": 2, "last": -1,
            }
            for word, idx in ordinals.items():
                if word in input_lower:
                    try:
                        matched_event = events[idx]
                    except IndexError:
                        matched_event = events[0]
                    break

        # Default to first if "it" or "that"
        if not matched_event and any(w in input_lower for w in ["it", "that", "the event"]):
            matched_event = events[0]

        if not matched_event:
            event_list = "\n".join(
                f"  {i}. {e['summary']} ({e.get('time', '')})"
                for i, e in enumerate(events, 1)
            )
            return AgentResponse(
                text=f"Which event do you want to delete?\n{event_list}",
                intent="calendar",
                elapsed=time.time() - start_time,
            )

        # Confirm deletion
        confirm_msg = (
            f"I'll delete '{matched_event['summary']}' "
            f"({matched_event.get('time', 'scheduled')}). Are you sure?"
        )

        self._pending_calendar_delete = matched_event.get("id", "")
        self._pending_calendar_delete_name = matched_event.get("summary", "event")

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", confirm_msg)

        return AgentResponse(
            text=confirm_msg,
            intent="calendar_delete",
            needs_confirmation=True,
            confidence=0.9,
            elapsed=time.time() - start_time,
        )

    async def _handle_calendar_move(self, user_input: str) -> AgentResponse:
        """Smart reschedule — LLM parses new time, finds event from context."""
        start_time = time.time()

        calendar_tool = self.tool_registry.get_tool("calendar") if self.tool_registry else None
        if not calendar_tool:
            return AgentResponse(text="Calendar isn't available.", intent="error",
                                 elapsed=time.time() - start_time)

        # Find event
        events = self._last_tool_results.get("events", [])
        if not events and hasattr(calendar_tool, '_last_events'):
            events = calendar_tool._last_events

        if not events:
            return AgentResponse(
                text="I don't see any recent events. Could you check your calendar first?",
                intent="calendar",
                elapsed=time.time() - start_time,
            )

        input_lower = user_input.lower()

        # Match event
        matched_event = None
        for event in events:
            summary = event.get("summary", "").lower()
            for word in input_lower.split():
                if len(word) > 3 and word in summary:
                    matched_event = event
                    break
            if matched_event:
                break

        if not matched_event and any(w in input_lower for w in ["it", "that", "the"]):
            matched_event = events[0]

        if not matched_event:
            return AgentResponse(
                text="Which event do you want to reschedule?",
                intent="calendar",
                elapsed=time.time() - start_time,
            )

        # Parse new time using LLM
        from datetime import datetime as dt, timedelta
        now = dt.now()

        prompt = (
            f"Extract the NEW time from this reschedule request.\n\n"
            f"Current date: {now.strftime('%A, %B %d, %Y')}\n"
            f"Request: \"{user_input}\"\n\n"
            f"Return ONLY JSON:\n"
            f'{{"date": "YYYY-MM-DD", "time": "HH:MM"}}\n'
            f"If only time mentioned, use today's date: {now.strftime('%Y-%m-%d')}\n"
            f"'tomorrow' = {(now + timedelta(days=1)).strftime('%Y-%m-%d')}\n"
            f"Use 24-hour format."
        )

        result = self.llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2, max_tokens=100,
        )

        try:
            content = result["content"].strip()
            start_idx = content.find("{")
            end_idx = content.rfind("}") + 1
            new_time = json.loads(content[start_idx:end_idx])
        except Exception:
            return AgentResponse(
                text="I couldn't understand the new time. Could you say something like 'move it to 6pm'?",
                intent="calendar",
                elapsed=time.time() - start_time,
            )

        new_date = new_time.get("date", now.strftime("%Y-%m-%d"))
        new_time_str = new_time.get("time", "09:00")

        try:
            new_dt = dt.strptime(f"{new_date} {new_time_str}", "%Y-%m-%d %H:%M")
            display = new_dt.strftime("%A, %B %d at %I:%M %p")
        except Exception:
            display = f"{new_date} at {new_time_str}"

        confirm_msg = (
            f"I'll move '{matched_event['summary']}' to {display}. Sound good?"
        )

        self._pending_calendar_move = {
            "event_id": matched_event.get("id", ""),
            "title": matched_event.get("summary", ""),
            "new_date": new_date,
            "new_time": new_time_str,
        }

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", confirm_msg)

        return AgentResponse(
            text=confirm_msg,
            intent="calendar_move",
            needs_confirmation=True,
            confidence=0.9,
            elapsed=time.time() - start_time,
        )
    

    # ════════════════════════════════════════════════════════
    # TRIP PLANNING
    # ════════════════════════════════════════════════════════

    async def _handle_trip_planning(
        self, user_input: str, user_profile: str = ""
    ) -> AgentResponse:
        """Handle comprehensive trip planning requests."""
        start_time = time.time()

        # Initialize trip planner if needed
        if not self._trip_planner:
            self._trip_planner = TripPlanner(
                tool_registry=self.tool_registry,
                llm=self.llm,
            )

        self._add_to_history("user", user_input)

        # Run the trip planner
        result = await self._trip_planner.plan_trip(
            user_input=user_input,
            user_profile=user_profile,
        )

        if result.get("needs_info"):
            self._add_to_history("assistant", result["formatted"])
            return AgentResponse(
                text=result["formatted"],
                intent="trip_planning",
                confidence=0.9,
                elapsed=time.time() - start_time,
            )

        # Check for conflicts
        if result.get("has_conflicts"):
            self._pending_trip_conflicts = True

        self._last_tool_name = "trip_planner"
        self._last_intent = "trip_planning"
        self._add_to_history("assistant", result["formatted"][:500] + "...")

        return AgentResponse(
            text=result["formatted"],
            intent="trip_planning",
            confidence=0.95,
            elapsed=time.time() - start_time,
        )

    async def _handle_trip_conflict_resolution(
        self, user_input: str
    ) -> AgentResponse:
        """Handle user's response about trip calendar conflicts."""
        start_time = time.time()
        self._pending_trip_conflicts = False

        if not self._trip_planner:
            return AgentResponse(
                text="No pending trip conflicts to resolve.",
                intent="trip_planning",
                elapsed=time.time() - start_time,
            )

        action = "cancel" if "cancel" in user_input.lower() else "reschedule"
        result = await self._trip_planner.resolve_conflicts(action=action)

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", result["formatted"])

        return AgentResponse(
            text=result["formatted"],
            intent="trip_planning",
            confidence=0.95,
            elapsed=time.time() - start_time,
        )
    
    async def _handle_email_compose(self, user_input: str) -> AgentResponse:
        """
        Smart email compose flow:
        1. LLM extracts recipient, subject, intent from natural language
        2. Look up contacts if name used instead of email
        3. LLM drafts the email body
        4. Show preview → confirm → send
        """
        start_time = time.time()

        # ── Try to resolve contacts ──
        contacts_context = ""
        if self.tool_registry:
            contacts_tool = self.tool_registry.get_tool("contacts")
            if contacts_tool and hasattr(contacts_tool, 'list_contacts'):
                try:
                    all_contacts = contacts_tool.list_contacts()
                    contacts_data = all_contacts.get("contacts", {})
                    if contacts_data:
                        lines = []
                        for name, info in contacts_data.items():
                            email = info.get("email", "")
                            if email:
                                lines.append(f"  {name}: {email}")
                        if lines:
                            contacts_context = "Known contacts:\n" + "\n".join(lines)
                except Exception:
                    pass

        # Also check user profile contacts
        if not contacts_context and self.memory:
            try:
                profile = self.memory.get_user_profile()
                if profile and hasattr(profile, 'to_dict'):
                    contacts = profile.to_dict().get("contacts", {})
                    if contacts:
                        lines = []
                        for name, info in contacts.items():
                            email = info.get("email", "")
                            if email:
                                lines.append(f"  {name}: {email}")
                        if lines:
                            contacts_context = "Known contacts:\n" + "\n".join(lines)
            except Exception:
                pass

        from datetime import datetime as dt, timedelta
        now = dt.now()

        prompt = (
            f"You are an email parser. Extract email details from this request.\n\n"
            f"Current date: {now.strftime('%A, %B %d, %Y')}\n"
            f"Current time: {now.strftime('%I:%M %p')}\n"
            f"User's name: {settings.BRUNO_USER_NAME}\n\n"
        )
        
        if contacts_context:
            prompt += f"{contacts_context}\n\n"
        
        prompt += (
            f"User request: \"{user_input}\"\n\n"
            f"Extract and return ONLY this JSON (no other text):\n"
            f'{{\n'
            f'  "to": "recipient email address",\n'
            f'  "recipient_name": "recipient name if known",\n'
            f'  "subject": "email subject line",\n'
            f'  "intent": "what the user wants to say",\n'
            f'  "tone": "casual|formal|friendly"\n'
            f'}}\n\n'
            f"RULES:\n"
            f"- If an email address is in the request, use it directly\n"
            f"- If a name is given, look it up in Known contacts above\n"
            f"- If no email found, set to to empty string\n"
            f"- Generate a clear, natural subject line\n"
            f"- 'tomorrow' = {(now + timedelta(days=1)).strftime('%A, %B %d')}\n"
            f"- Capture the INTENT of the email (e.g., 'inviting for lunch tomorrow')\n"
        )

        try:
            result = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=300,
            )

            content = result["content"].strip()

            # Parse JSON
            email_data = None
            try:
                email_data = json.loads(content)
            except json.JSONDecodeError:
                start_idx = content.find("{")
                end_idx = content.rfind("}") + 1
                if start_idx != -1 and end_idx > start_idx:
                    try:
                        email_data = json.loads(content[start_idx:end_idx])
                    except json.JSONDecodeError:
                        pass

            if not email_data:
                return AgentResponse(
                    text="I couldn't understand the email details. Could you try something like:\n"
                         "'Send an email to john@gmail.com about the meeting tomorrow'",
                    intent="email",
                    elapsed=time.time() - start_time,
                )

            to_addr = email_data.get("to", "").strip()
            recipient_name = email_data.get("recipient_name", "").strip()
            subject = email_data.get("subject", "").strip()
            intent_text = email_data.get("intent", "").strip()
            tone = email_data.get("tone", "friendly").strip()

            # If no email address found, ask
            if not to_addr or "@" not in to_addr:
                # Try to find in contacts by name
                if recipient_name:
                    found_email = self._lookup_contact_email(recipient_name)
                    if found_email:
                        to_addr = found_email
                
                if not to_addr or "@" not in to_addr:
                    msg = f"I don't have an email address for '{recipient_name or 'the recipient'}'. "
                    msg += "Could you provide the email address?"
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", msg)
                    return AgentResponse(
                        text=msg,
                        intent="email",
                        elapsed=time.time() - start_time,
                    )

            # ── Draft the email body using LLM ──
            draft_prompt = (
                f"Write an email body for the following:\n\n"
                f"To: {recipient_name or to_addr}\n"
                f"Subject: {subject}\n"
                f"Intent: {intent_text}\n"
                f"Tone: {tone}\n"
                f"Sender: {settings.BRUNO_USER_NAME}\n\n"
                f"Write ONLY the email body. No subject line. No 'Subject:' prefix.\n"
                f"Keep it concise (2-5 sentences). Sound natural and human.\n"
                f"Sign off with the user's name: {settings.BRUNO_USER_NAME}"
            )

            draft_result = self.llm.chat(
                messages=[{"role": "user", "content": draft_prompt}],
                temperature=0.7,
                max_tokens=400,
            )

            draft_body = draft_result["content"].strip()
            
            # Clean up
            for prefix in ["Subject:", "Email:", "Body:", "To:"]:
                if draft_body.startswith(prefix):
                    draft_body = draft_body[len(prefix):].strip()
            draft_body = draft_body.strip('"').strip("'").strip()

            # ── Store pending email and show preview ──
            self._pending_email_compose = {
                "to": to_addr,
                "recipient_name": recipient_name,
                "subject": subject,
                "body": draft_body,
                "intent": intent_text,
            }

            display_to = f"{recipient_name} ({to_addr})" if recipient_name else to_addr

            preview = (
                f"Here's the email I'll send:\n\n"
                f"📧 **To:** {display_to}\n"
                f"📌 **Subject:** {subject}\n\n"
                f"\"{draft_body}\"\n\n"
                f"Should I send this, or would you like to make changes?"
            )

            self._add_to_history("user", user_input)
            self._add_to_history("assistant", preview)

            logger.info(f"Email compose: to={to_addr}, subject={subject}")

            return AgentResponse(
                text=preview,
                intent="email_compose",
                needs_confirmation=True,
                confidence=0.9,
                elapsed=time.time() - start_time,
            )

        except Exception as e:
            logger.error(f"Email compose error: {e}", exc_info=True)
            self._pending_email_compose = None
            error_msg = "I had trouble composing that email. Could you try again?"
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", error_msg)
            return AgentResponse(
                text=error_msg,
                intent="error",
                elapsed=time.time() - start_time,
            )

    def _lookup_contact_email(self, name: str) -> str:
        """Look up a contact's email from profile/contacts."""
        # Try contacts tool
        if self.tool_registry:
            contacts_tool = self.tool_registry.get_tool("contacts")
            if contacts_tool and hasattr(contacts_tool, 'search_contact'):
                try:
                    result = contacts_tool.search_contact(name=name)
                    contacts = result.get("contacts", [])
                    if contacts:
                        return contacts[0].get("email", "")
                except Exception:
                    pass

        # Try user profile
        if self.memory and hasattr(self.memory, 'get_user_profile'):
            try:
                profile = self.memory.get_user_profile()
                if profile:
                    results = profile.search_contacts(name)
                    if results:
                        return results[0].get("email", "")
            except Exception:
                pass

        return ""

    async def _handle_reply_flow(self, user_input: str) -> AgentResponse:
        """
        Start the email reply flow:
        1. Read the full email
        2. LLM summarizes it and asks what user wants to say
        """
        start_time = time.time()

        # ─── FIND THE EMAIL ───
        gmail_tool = self.tool_registry.get_tool("gmail") if self.tool_registry else None
        if not gmail_tool:
            return AgentResponse(
                text="Gmail isn't available right now.",
                intent="error",
                elapsed=time.time() - start_time,
            )

        # Find the email ID from context
        input_lower = user_input.lower()
        from_sender = ""
        subject = ""

        # Extract sender/subject from user input
        if self._last_tool_results.get("emails"):
            emails = self._last_tool_results["emails"]
            for email in emails:
                sender = email.get("from", "").lower()
                subj = email.get("subject", "").lower()
                for word in input_lower.split():
                    if len(word) > 3 and (word in sender or word in subj):
                        from_sender = email.get("from", "")
                        subject = email.get("subject", "")
                        break
                if from_sender:
                    break

        # Read full email
        full_email = gmail_tool.read_email_full(
            from_sender=from_sender,
            subject=subject,
            previous_result=self._last_tool_results,
        )

        if "error" in full_email:
            return AgentResponse(
                text=f"Couldn't find that email. {full_email['error']}",
                intent="error",
                elapsed=time.time() - start_time,
            )

        # ─── LLM: Summarize and Ask User ───
        email_from = full_email.get("from", "Unknown")
        email_subject = full_email.get("subject", "No Subject")
        email_body = full_email.get("body", full_email.get("snippet", ""))

        # Truncate body for LLM context
        if len(email_body) > 1000:
            email_body = email_body[:1000] + "..."

        prompt = (
            f"You are Bruno, a personal AI assistant. "
            f"The user wants to reply to this email.\n\n"
            f"From: {email_from}\n"
            f"Subject: {email_subject}\n"
            f"Body:\n{email_body}\n\n"
            f"Summarize the email in 1-2 sentences and ask the user what they'd "
            f"like to reply. Be natural and conversational.\n"
            f"For example: 'RS Gaming invited you to dinner tomorrow at 8 PM. "
            f"Would you like to accept, decline, or say something specific?'\n"
            f"Keep it short and clear."
        )

        system = self.llm.prompts.system_prompt(
            user_name=settings.BRUNO_USER_NAME,
        )

        result = self.llm.chat(
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=200,
        )

        summary_question = result["content"].strip()

        # ─── STORE REPLY FLOW STATE ───
        self._pending_reply = {
            "state": "awaiting_user_intent",
            "message_id": full_email.get("id", ""),
            "from_sender": email_from,
            "subject": email_subject,
            "body": email_body,
            "snippet": full_email.get("snippet", ""),
            "thread_id": full_email.get("thread_id", ""),
            "message_id_header": full_email.get("message_id_header", ""),
            "draft_body": "",
        }

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", summary_question)

        logger.info(f"Reply flow started: {email_from} - {email_subject}")

        return AgentResponse(
            text=summary_question,
            intent="email_reply",
            confidence=0.9,
            elapsed=time.time() - start_time,
        )

    async def _handle_pending_reply(self, user_input: str) -> Optional[AgentResponse]:
        """
        Handle ongoing email reply flow.
        States: awaiting_user_intent → awaiting_confirmation → done
        """
        if not self._pending_reply:
            return None

        start_time = time.time()
        state = self._pending_reply["state"]
        input_lower = user_input.lower().strip()

        # ─── CHECK FOR CANCEL ───
        cancel_words = ["cancel", "nevermind", "never mind", "forget it",
                        "stop", "abort", "don't reply", "no thanks"]
        if any(w in input_lower for w in cancel_words):
            self._pending_reply = None
            cancel_msg = "Alright, cancelled the reply."
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", cancel_msg)
            return AgentResponse(
                text=cancel_msg, intent="cancelled",
                elapsed=time.time() - start_time,
            )

        # ─── STATE: AWAITING USER INTENT ───
        if state == "awaiting_user_intent":
            return await self._draft_reply_from_intent(user_input, start_time)

        # ─── STATE: AWAITING CONFIRMATION ───
        if state == "awaiting_confirmation":
            return await self._handle_reply_confirmation(user_input, start_time)

        # Unknown state — clear
        self._pending_reply = None
        return None

    async def _draft_reply_from_intent(
        self, user_input: str, start_time: float
    ) -> AgentResponse:
        """
        User gave their intent (e.g., "yes I'll go").
        LLM drafts a reply email and presents it for approval.
        """
        reply_data = self._pending_reply

        prompt = (
            f"You are drafting an email reply for the user.\n\n"
            f"Original email:\n"
            f"  From: {reply_data['from_sender']}\n"
            f"  Subject: {reply_data['subject']}\n"
            f"  Body: {reply_data['body'][:800]}\n\n"
            f"The user wants to reply with this intent: \"{user_input}\"\n\n"
            f"Write ONLY the email reply body. No subject line.\n"
            f"Make it sound natural and human — match the tone of the original email.\n"
            f"If the original is casual, be casual. If formal, be formal.\n"
            f"Keep it concise (2-5 sentences).\n"
            f"The user's name is {settings.BRUNO_USER_NAME}."
        )

        result = self.llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=300,
        )

        draft_body = result["content"].strip()

        # Clean up: remove quotes, "Subject:", etc. if LLM added them
        for prefix in ["Subject:", "Re:", "Body:", "Reply:", "Email:"]:
            if draft_body.startswith(prefix):
                draft_body = draft_body[len(prefix):].strip()
        draft_body = draft_body.strip('"').strip("'").strip()

        # Store draft
        self._pending_reply["draft_body"] = draft_body
        self._pending_reply["state"] = "awaiting_confirmation"

        # Present to user
        response_text = (
            f"Here's what I'll send to {reply_data['from_sender']}:\n\n"
            f"\"{draft_body}\"\n\n"
            f"Should I send this, or would you like to make changes?"
        )

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", response_text)

        logger.info("Reply draft generated, awaiting confirmation")

        return AgentResponse(
            text=response_text,
            intent="email_reply",
            needs_confirmation=True,
            confidence=0.9,
            elapsed=time.time() - start_time,
        )

    async def _handle_reply_confirmation(
        self, user_input: str, start_time: float
    ) -> AgentResponse:
        """
        User is confirming, rejecting, or requesting changes to the draft.
        """
        input_lower = user_input.lower().strip()
        reply_data = self._pending_reply

        # ─── CHECK: SEND CONFIRMATION ───
        send_words = [
            "yes", "yeah", "yep", "sure", "ok", "okay", "send",
            "send it", "go ahead", "do it", "confirm", "proceed",
            "yup", "ye", "ya", "yess", "alright", "absolutely",
            "definitely", "please", "pls", "perfect", "looks good",
            "that's good", "that works", "lgtm", "ship it",
        ]

        if any(w in input_lower for w in send_words) and len(input_lower.split()) < 8:
            # ─── SEND THE REPLY ───
            return await self._send_reply(start_time)

        # ─── CHECK: REJECT / START OVER ───
        reject_words = ["no", "nah", "nope", "start over", "redo",
                        "try again", "rewrite", "write again"]
        if any(input_lower == w for w in reject_words):
            self._pending_reply["state"] = "awaiting_user_intent"
            msg = "Alright, what would you like to say instead?"
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", msg)
            return AgentResponse(
                text=msg, intent="email_reply",
                elapsed=time.time() - start_time,
            )

        # ─── OTHERWISE: TREAT AS CHANGE REQUEST ───
        return await self._modify_draft(user_input, start_time)

    async def _modify_draft(
        self, user_input: str, start_time: float
    ) -> AgentResponse:
        """User wants changes to the draft. LLM rewrites."""
        reply_data = self._pending_reply
        current_draft = reply_data["draft_body"]

        prompt = (
            f"You drafted this email reply:\n"
            f"\"{current_draft}\"\n\n"
            f"The user wants these changes: \"{user_input}\"\n\n"
            f"Rewrite the reply incorporating these changes.\n"
            f"Write ONLY the email body. Keep it concise.\n"
            f"The user's name is {settings.BRUNO_USER_NAME}."
        )

        result = self.llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=300,
        )

        new_draft = result["content"].strip()
        for prefix in ["Subject:", "Re:", "Body:", "Reply:", "Email:"]:
            if new_draft.startswith(prefix):
                new_draft = new_draft[len(prefix):].strip()
        new_draft = new_draft.strip('"').strip("'").strip()

        # Update draft
        self._pending_reply["draft_body"] = new_draft

        response_text = (
            f"Updated reply:\n\n"
            f"\"{new_draft}\"\n\n"
            f"Should I send this, or more changes?"
        )

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", response_text)

        logger.info("Reply draft updated")

        return AgentResponse(
            text=response_text,
            intent="email_reply",
            needs_confirmation=True,
            confidence=0.9,
            elapsed=time.time() - start_time,
        )

    async def _send_reply(self, start_time: float) -> AgentResponse:
        """Actually send the confirmed reply."""
        reply_data = self._pending_reply
        self._pending_reply = None  # Clear state

        gmail_tool = self.tool_registry.get_tool("gmail") if self.tool_registry else None
        if not gmail_tool:
            return AgentResponse(
                text="Gmail isn't available right now.",
                intent="error",
                elapsed=time.time() - start_time,
            )

        # Send the reply
        result = gmail_tool.reply_email(
            message_id=reply_data["message_id"],
            body=reply_data["draft_body"],
        )

        if result.get("success"):
            response_text = (
                f"Reply sent to {reply_data['from_sender']} "
                f"regarding '{reply_data['subject']}'!"
            )
        elif result.get("error"):
            response_text = f"Failed to send reply: {result['error']}"
        else:
            response_text = "Something went wrong sending the reply."

        self._add_to_history("user", "[confirmed send]")
        self._add_to_history("assistant", response_text)

        logger.info(f"Reply sent: {result.get('success', False)}")

        return AgentResponse(
            text=response_text,
            intent="email",
            tool_results=[result],
            confidence=0.95,
            elapsed=time.time() - start_time,
        )
    
    def _is_remember_command(self, user_input: str) -> bool:
        """Check if user wants Bruno to remember something."""
        input_lower = user_input.lower()
        patterns = [
            "remember that", "remember my", "remember i",
            "don't forget", "keep in mind", "note that",
            "my favorite", "i like", "i love", "i prefer",
            "i live in", "i work at", "i work as", "my name is",
            "my birthday is", "i was born",
        ]
        return any(p in input_lower for p in patterns)

    def _is_recall_command(self, user_input: str) -> bool:
        """Check if user is asking Bruno to recall something."""
        input_lower = user_input.lower()
        patterns = [
            "do you remember", "do you recall", "what do you know about",
            "what's my", "what is my", "whats my",
            "what do you remember", "what have i told you",
        ]
        return any(p in input_lower for p in patterns)

    async def _handle_remember(self, user_input: str) -> AgentResponse:
        """Store a fact the user tells us."""
        start_time = time.time()

        # Use LLM to extract the fact
        prompt = (
            f"The user wants you to remember something.\n"
            f"User said: \"{user_input}\"\n\n"
            f"Extract the fact to remember. Return ONLY JSON:\n"
            f'{{\n'
            f'  "fact": "the fact to store",\n'
            f'  "category": "personal|preference|relationship|schedule|custom",\n'
            f'  "key": "short label like favorite_food or location",\n'
            f'  "value": "the value like Pizza Hut or Mumbai"\n'
            f'}}\n'
        )

        try:
            result = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2, max_tokens=200,
            )

            content = result["content"].strip()
            fact_data = None
            try:
                fact_data = json.loads(content)
            except json.JSONDecodeError:
                start_idx = content.find("{")
                end_idx = content.rfind("}") + 1
                if start_idx != -1 and end_idx > start_idx:
                    try:
                        fact_data = json.loads(content[start_idx:end_idx])
                    except json.JSONDecodeError:
                        pass

            if fact_data:
                fact_text = fact_data.get("fact", user_input)
                category = fact_data.get("category", "custom")
                key = fact_data.get("key", "")
                value = fact_data.get("value", "")

                # Store in long-term memory
                if self.memory and hasattr(self.memory, 'store_fact'):
                    await self.memory.store_fact(
                        fact=fact_text,
                        category=category,
                        key=key,
                        confidence=0.9,
                    )

                # Also update profile if it's a preference/personal fact
                if self.memory and hasattr(self.memory, 'update_profile'):
                    if category in ("personal", "preference"):
                        profile_category = "preferences" if category == "preference" else "personal"
                        self.memory.update_profile(profile_category, key, value)

                response = f"Got it! I'll remember that. {fact_text}"
            else:
                response = f"I'll remember that, {settings.BRUNO_USER_NAME}!"

                # Store raw fact
                if self.memory and hasattr(self.memory, 'store_fact'):
                    await self.memory.store_fact(
                        fact=user_input,
                        category="custom",
                        confidence=0.7,
                    )

        except Exception as e:
            logger.error(f"Remember command error: {e}")
            response = f"I'll try to remember that!"

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", response)

        return AgentResponse(
            text=response, intent="memory",
            confidence=0.95, elapsed=time.time() - start_time,
        )

    async def _handle_recall(self, user_input: str) -> AgentResponse:
        """Recall something from memory."""
        start_time = time.time()

        memories = []
        
        if self.memory and hasattr(self.memory, 'recall'):
            memories = await self.memory.recall(user_input)

        if memories and memories[0] != "I don't recall anything about that.":
            memory_text = "\n".join(f"  • {m}" for m in memories[:5])
            
            prompt = (
                f"You are Bruno. The user asks: \"{user_input}\"\n\n"
                f"Here's what you remember:\n{memory_text}\n\n"
                f"Answer their question naturally using these memories. "
                f"Be specific and confident about what you remember."
            )
            
            system = self.llm.prompts.system_prompt(user_name=settings.BRUNO_USER_NAME)
            result = self.llm.chat(
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7, max_tokens=200,
            )
            response = result["content"].strip()
        else:
            response = f"I don't recall anything specific about that, {settings.BRUNO_USER_NAME}. Would you like to tell me?"

        self._add_to_history("user", user_input)
        self._add_to_history("assistant", response)

        return AgentResponse(
            text=response, intent="memory",
            confidence=0.85, elapsed=time.time() - start_time,
        )
    
        # ════════════════════════════════════════════════════════
    # FOLLOW-UP DETECTION
    # ════════════════════════════════════════════════════════

    async def _detect_followup(self, user_input: str) -> Optional[AgentResponse]:
        """
        Detect if the user's input is a follow-up to a previous tool result.
        
        Examples:
        - Previous: read_emails → User: "yes the dinner one" → read_email_full
        - Previous: read_emails → User: "open the second one" → read_email_full
        - Previous: read_email_full → User: "reply to it" → reply flow
        """
        if not self._last_tool_results:
            return None

        input_lower = user_input.lower().strip()
        start_time = time.time()

        # ─── FOLLOW-UP: User wants to open/read a specific email ───
        if self._last_tool_name == "gmail" and self._last_tool_action in (
            "read_emails", "search_emails", "summarize_emails"
        ):
            emails = self._last_tool_results.get("emails", [])
            if not emails:
                return None

            # Detect "open/read/show/yes" patterns
            open_keywords = [
                "yes", "yeah", "yep", "open", "read", "show", "view",
                "what does it say", "tell me more", "details",
                "open it", "read it", "show me", "the one",
            ]

            is_followup = any(k in input_lower for k in open_keywords)

            if not is_followup:
                return None

            # Find which email they're referring to
            matched_email = self._match_email_from_input(input_lower, emails)

            if not matched_email:
                return None

            # Actually read the full email
            gmail_tool = self.tool_registry.get_tool("gmail") if self.tool_registry else None
            if not gmail_tool:
                return None

            logger.info(f"Follow-up: reading full email id={matched_email.get('id', '')[:20]}...")

            full_email = gmail_tool.read_email_full(
                message_id=matched_email.get("id", ""),
            )

            if "error" in full_email:
                return None

            # Store the full email in results
            self._store_tool_results(
                "gmail", "read_email_full", "email",
                {"results": [{"success": True, "result": full_email}]},
            )

            # Use LLM to present the email naturally
            email_body = full_email.get("body", full_email.get("snippet", ""))
            if len(email_body) > 1500:
                email_body = email_body[:1500] + "..."

            prompt = (
                f"You are Bruno, a personal AI assistant for {settings.BRUNO_USER_NAME}.\n"
                f"The user asked to read this email. Present it naturally.\n\n"
                f"From: {full_email.get('from', 'Unknown')}\n"
                f"Subject: {full_email.get('subject', 'No Subject')}\n"
                f"Date: {full_email.get('date', '')}\n"
                f"Body:\n{email_body}\n\n"
                f"Present the email content to the user in a natural, conversational way. "
                f"Read out the key points. Then ask if they'd like to reply, delete, or do something else."
            )

            system = self.llm.prompts.system_prompt(
                user_name=settings.BRUNO_USER_NAME,
            )

            result = self.llm.chat(
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
                max_tokens=300,
            )

            response_text = result["content"].strip()

            self._add_to_history("user", user_input)
            self._add_to_history("assistant", response_text)

            return AgentResponse(
                text=response_text,
                intent="email",
                tool_results=[{"success": True, "result": full_email}],
                confidence=0.95,
                elapsed=time.time() - start_time,
            )

        # ─── FOLLOW-UP: User read full email and wants to reply ───
        if self._last_tool_name == "gmail" and self._last_tool_action == "read_email_full":
            reply_keywords = ["reply", "respond", "answer", "write back", "yes"]
            if any(k in input_lower for k in reply_keywords):
                # Redirect to reply flow
                return await self._handle_reply_flow(user_input)
            
        # ─── FOLLOW-UP: User wants weather for different city ───
        if self._last_tool_name == "weather":
            # User says "yes goa" or just "goa" or "check delhi"
            # Strip common words, what's left is the city

            # ─── ESCAPE CHECK: Is this clearly NOT a weather follow-up? ───
            non_weather_commands = [
                "remind", "reminder", "alarm", "timer",
                "play", "song", "music", "spotify", "playlist",
                "email", "mail", "send", "compose", "draft", "inbox",
                "calendar", "calender", "schedule", "meeting", "event",
                "create", "make", "generate", "build",
                "pdf", "document", "word", "excel", "powerpoint", "presentation",
                "recipe", "cook", "meal", "food",
                "joke", "fact", "quote", "motivat",
                "movie", "book", "recommend", "suggest",
                "code", "debug", "python", "script",
                "news", "headline",
                "birthday", "contact",
                "direction", "navigate", "route",
                "trip", "flight", "hotel", "travel",
                "calculate", "convert",
                "whatsapp",
            ]
            if any(k in input_lower for k in non_weather_commands):
                # Not a weather follow-up — let normal processing handle it
                pass
            else:
                strip_words = [
                    "yes", "yeah", "yep", "ok", "sure", "check", "what",
                    "about", "and", "also", "how", "about", "now", "please",
                    "pls", "show", "get", "tell", "me", "the", "in", "for",
                    "of", "at", "is", "it", "a", "an",
                ]
                words = [w for w in input_lower.split()
                         if w not in strip_words and len(w) > 1]

                if words:
                    potential_city = " ".join(words).title()

                    # Verify it's not a tool keyword
                    non_city_words = [
                        "weather", "temperature", "forecast", "rain",
                        "sunny", "cloudy", "humid", "wind",
                    ]
                    # Check EACH word individually, not the whole string
                    is_city = not any(
                        w in non_city_words for w in potential_city.lower().split()
                    )

                    if is_city and len(potential_city) > 1:
                        weather_tool = self.tool_registry.get_tool("weather") if self.tool_registry else None
                        if weather_tool:
                            result = weather_tool.get_weather(city=potential_city)

                            if result.get("error"):
                                pass  # Fall through to normal processing
                            else:
                                self._store_tool_results(
                                    "weather", "current", "weather",
                                    {"results": [{"success": True, "result": result}]},
                                )

                                response_text = result.get("formatted", str(result))
                                self._add_to_history("user", user_input)
                                self._add_to_history("assistant", response_text)

                                return AgentResponse(
                                    text=response_text,
                                    intent="weather",
                                    tool_results=[{"success": True, "result": result}],
                                    confidence=0.95,
                                    elapsed=time.time() - start_time,
                                )
                        
                       # ─── FOLLOW-UP: User wants details about specific news article ───
        if self._last_tool_name == "news":
            articles = self._last_tool_results.get("articles", [])
            if articles:
                # ── ESCAPE CHECK: Is this a NEW command, not a follow-up? ──
                new_command_signals = [
                    "@" in input_lower,                              # email address
                    "gmail.com" in input_lower,
                    "yahoo.com" in input_lower,
                    "outlook.com" in input_lower,
                    re.search(r'\b\d{10}\b', input_lower),           # phone number
                    input_lower.startswith("play "),
                    input_lower.startswith("set "),
                    input_lower.startswith("create "),
                    input_lower.startswith("open "),
                    input_lower.startswith("send "),
                    input_lower.startswith("remind "),
                    input_lower.startswith("schedule "),
                    input_lower.startswith("add "),
                    input_lower.startswith("call "),
                    input_lower.startswith("search "),
                ]
                
                # Check for clear non-news intents
                non_news_keywords = [
                    "email", "mail to", "mail him", "mail her", "mail them",
                    "send to", "send him", "send her", "compose",
                    "calendar", "schedule", "meeting", "appointment",
                    "remind me", "reminder", "alarm",
                    "play music", "play song", "spotify",
                    "weather", "temperature", "forecast",
                    "calculate", "convert", "how much",
                    "direction", "navigate", "route",
                    "whatsapp", "call",
                    "inviting", "invite", "invitation",
                ]
                
                has_new_command = any(s for s in new_command_signals if s)
                has_non_news = any(k in input_lower for k in non_news_keywords)
                
                # Also check: does the input have a verb that implies action on SOMEONE/SOMETHING?
                # "mail rsgaming" is clearly NOT about news
                action_to_person = bool(re.search(
                    r'\b(?:mail|email|send|invite|call|text|message|remind|tell)\b\s+\S+@|\b(?:mail|email|send|invite|call|text|message|remind|tell)\b\s+[A-Z]',
                    user_input  # use original case for proper noun detection
                ))
                
                if has_new_command or has_non_news or action_to_person:
                    logger.debug(
                        f"News follow-up skipped — detected new command: "
                        f"signals={has_new_command}, non_news={has_non_news}, "
                        f"action_person={action_to_person}"
                    )
                    # Don't return — let it fall through to normal processing
                else:
                    # ── This IS a news follow-up — proceed with matching ──
                    stop_words = {
                        "what", "is", "are", "was", "were", "been", "being",
                        "do", "does", "did", "has", "have", "had",
                        "can", "could", "will", "would", "shall", "should",
                        "may", "might", "must",
                        "i", "me", "my", "you", "your", "he", "she", "it",
                        "we", "they", "them", "his", "her", "its", "our",
                        "their", "this", "that", "these", "those",
                        "and", "or", "but", "nor", "for", "yet", "so",
                        "in", "on", "at", "to", "of", "by", "from", "with",
                        "into", "onto", "upon", "out", "up", "down",
                        "about", "after", "before", "between", "through",
                        "the", "a", "an", "bring", "whole", "full", "more",
                        "tell", "me", "show", "get", "give", "read", "open",
                        "want", "need", "like", "please", "pls",
                        "news", "article", "articles", "details", "detail",
                        "headline", "headlines", "story", "stories",
                        "entire", "complete", "all", "every",
                        "whats", "how", "why", "when", "where", "who",
                        "just", "also", "too", "very", "really", "much",
                        "know", "see", "look", "find", "check",
                        "some", "any", "each", "not", "no", "yes",
                    }
                    keywords = [
                        w for w in input_lower.split()
                        if w not in stop_words and len(w) > 2
                    ]

                    best_article = None
                    best_score = 0

                    for article in articles:
                        title_lower = article.get("title", "").lower()
                        summary_lower = article.get("summary", "").lower()
                        score = 0
                        for keyword in keywords:
                            if keyword in title_lower:
                                score += 5
                            if keyword in summary_lower:
                                score += 2
                        if score > best_score:
                            best_score = score
                            best_article = article

                    if not best_article or best_score == 0:
                        ordinals = {
                            "first": 0, "1st": 0, "one": 0,
                            "second": 1, "2nd": 1, "two": 1,
                            "third": 2, "3rd": 2, "three": 2,
                            "fourth": 3, "4th": 3, "four": 3,
                            "fifth": 4, "5th": 4, "five": 4,
                            "last": -1,
                        }
                        for word, idx in ordinals.items():
                            if word in input_lower:
                                try:
                                    best_article = articles[idx]
                                    best_score = 10
                                except IndexError:
                                    best_article = articles[0]
                                    best_score = 10
                                break

                    if best_article and best_score > 0:
                        news_tool = self.tool_registry.get_tool("news") if self.tool_registry else None
                        full_content = ""
                        
                        if news_tool and hasattr(news_tool, '_get_full_article'):
                            full_result = news_tool._get_full_article(best_article)
                            full_content = full_result.get("full_content", "")
                        
                        if not full_content:
                            full_content = best_article.get("summary", "")
                        
                        full_content = re.sub(r'<[^>]+>', '', full_content).strip()

                        prompt = (
                            f"You are Bruno, a personal AI assistant for {settings.BRUNO_USER_NAME}.\n"
                            f"The user previously saw these headlines:\n"
                        )
                        for i, a in enumerate(articles, 1):
                            prompt += f"  {i}. {a['title']}\n"

                        prompt += (
                            f"\nThey asked about: \"{user_input}\"\n"
                            f"Matching article:\n"
                            f"  Title: {best_article.get('title', '')}\n"
                            f"  Source: {best_article.get('source', '')}\n"
                            f"  Published: {best_article.get('time_ago', best_article.get('published', ''))}\n"
                        )
                        
                        if full_content and len(full_content) > 100:
                            prompt += f"  Full Content:\n{full_content[:2500]}\n\n"
                            prompt += (
                                "Present the article content in a clear, natural way. "
                                "Summarize the key points from the content above. "
                                "Be informative — the user wants to know what happened. "
                                "At the end, ask if they want to know about any other headline."
                            )
                        else:
                            prompt += (
                                f"  Link: {best_article.get('link', '')}\n\n"
                                "The RSS feed didn't have the full story. "
                                "Share what we know from the headline and any available summary. "
                                "Provide the link so they can read the full story. "
                                "Ask if they want to know about any other headline."
                            )

                        system = self.llm.prompts.system_prompt(
                            user_name=settings.BRUNO_USER_NAME,
                        )

                        result = self.llm.chat(
                            messages=[
                                {"role": "system", "content": system},
                                {"role": "user", "content": prompt},
                            ],
                            temperature=0.7,
                            max_tokens=500,
                        )

                        response_text = result["content"].strip()

                        self._add_to_history("user", user_input)
                        self._add_to_history("assistant", response_text)

                        logger.info(
                            f"News follow-up: matched '{best_article.get('title', '')[:50]}' "
                            f"(score={best_score})"
                        )

                        return AgentResponse(
                            text=response_text,
                            intent="news",
                            tool_results=[{"success": True, "result": best_article}],
                            confidence=0.95,
                            elapsed=time.time() - start_time,
                        )
                    

        # ─── FOLLOW-UP: Calendar operations ───
        if self._last_tool_name == "calendar":
            if self._is_calendar_delete_request(user_input):
                return await self._handle_calendar_delete(user_input)
            if self._is_calendar_move_request(user_input):
                return await self._handle_calendar_move(user_input)
            
        # ─── FOLLOW-UP: Calculator / Unit Converter precision ───
        if self._last_tool_name in ("calculator", "unit_converter"):
            precision_words = [
                "exact", "exactly", "precise", "precisely", "decimal",
                "more detail", "full", "accurate", "round",
            ]
            different_unit_words = [
                "in ", "to ", "into ", "as ", "what about",
            ]
            
            if any(w in input_lower for w in precision_words):
                # User wants exact value — we already have it
                prev = self._last_tool_results
                formatted = prev.get("formatted", "")
                result_val = prev.get("result", prev.get("numeric", ""))
                
                if result_val:
                    # Get maximum precision result
                    try:
                        precise = f"{float(result_val):.10g}"
                    except (ValueError, TypeError):
                        precise = str(result_val)
                    
                    prompt = (
                        f"You are Bruno. The user previously asked for a calculation.\n"
                        f"Result: {formatted}\n"
                        f"Exact value: {precise}\n"
                        f"The user now asks: \"{user_input}\"\n"
                        f"Give the EXACT precise value. Be specific with decimal places."
                    )
                    
                    system = self.llm.prompts.system_prompt(user_name=settings.BRUNO_USER_NAME)
                    result = self.llm.chat(
                        messages=[
                            {"role": "system", "content": system},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.3, max_tokens=150,
                    )
                    
                    response_text = result["content"].strip()
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response_text)
                    
                    return AgentResponse(
                        text=response_text, intent="calculate",
                        confidence=0.95, elapsed=time.time() - start_time,
                    )
            
            # User wants different unit or another calculation
            if any(w in input_lower for w in different_unit_words):
                # Re-run with new parameters
                converter = self.tool_registry.get_tool("unit_converter") if self.tool_registry else None
                if converter:
                    result = converter.convert(query=user_input)
                    if "error" not in result:
                        self._store_tool_results(
                            "unit_converter", "convert", "calculate",
                            {"results": [{"success": True, "result": result}]},
                        )
                        response_text = result.get("formatted", str(result))
                        self._add_to_history("user", user_input)
                        self._add_to_history("assistant", response_text)
                        return AgentResponse(
                            text=response_text, intent="calculate",
                            confidence=0.95, elapsed=time.time() - start_time,
                        )
                    
        # ─── FOLLOW-UP: Music — controls, selection, and new commands ───
        if self._last_tool_name == "music":
            music_tool = self.tool_registry.get_tool("music") if self.tool_registry else None
            if music_tool:

                 # ═══ ESCAPE: Skip if clearly not music ═══
                _non_music = ["trip", "travel", "plan", "email", "mail", "calendar", "schedule", "remind", "weather", "news", "recipe", "cook", "calculate", "convert", "pdf", "document", "code", "joke", "quote", "movie", "book", "birthday", "contact", "direction", "flight", "hotel", "whatsapp", "excel", "powerpoint"]
                if any(k in input_lower for k in _non_music):
                    return None

                
                
                # ═══ PLAYBACK CONTROLS (must check FIRST) ═══
                
                # Pause/Stop
                if input_lower.strip() in ["stop", "pause", "shut up", "quiet", "enough", "mute"]:
                    result = music_tool.pause_music()
                    response = result.get("formatted", "Music paused.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "pause_music", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Resume
                if input_lower.strip() in ["resume", "unpause", "continue"]:
                    result = music_tool.resume_music()
                    response = result.get("formatted", "Music resumed.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "resume_music", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Next track
                if input_lower.strip() in ["next", "skip"] or any(
                    p in input_lower for p in ["next song", "next track", "skip song", "skip track", "skip this"]
                ):
                    result = music_tool.next_track()
                    response = result.get("formatted", "Skipped to next track.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "next_track", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Previous track
                if input_lower.strip() in ["previous", "prev", "back"] or any(
                    p in input_lower for p in ["previous song", "previous track", "go back", "last song"]
                ):
                    result = music_tool.previous_track()
                    response = result.get("formatted", "Playing previous track.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "previous_track", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Volume
                if "volume" in input_lower or input_lower.startswith("vol ") or input_lower.startswith("set vol"):
                    import re as _re
                    vol_match = _re.search(r'(\d+)', input_lower)
                    vol = int(vol_match.group(1)) if vol_match else 50
                    vol = max(0, min(100, vol))
                    result = music_tool.set_volume(volume=vol)
                    response = result.get("formatted", f"Volume set to {vol}%")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "set_volume", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Shuffle
                if "shuffle" in input_lower:
                    result = music_tool.toggle_shuffle(query=user_input)
                    response = result.get("formatted", "Shuffle toggled.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "toggle_shuffle", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # Repeat
                if any(w in input_lower for w in ["repeat", "loop"]):
                    result = music_tool.toggle_repeat(query=user_input)
                    response = result.get("formatted", "Repeat toggled.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "toggle_repeat", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # What's playing
                if any(p in input_lower for p in [
                    "what's playing", "whats playing", "now playing",
                    "currently playing", "what song", "current song",
                ]):
                    result = music_tool.current_track()
                    response = result.get("formatted", "Nothing playing.")
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    self._store_tool_results("music", "current_track", "music",
                        {"results": [{"success": True, "result": result}]})
                    return AgentResponse(text=response, intent="music",
                        confidence=0.95, elapsed=time.time() - start_time)
                
                # ═══ PLAY COMMANDS ═══
                
                # "play [something]"
                if input_lower.startswith("play "):
                    remaining = input_lower[5:].strip()
                    
                    # "play it" / "play that" = confirm previous
                    if remaining in ["it", "that", "this", ""]:
                        search_results = getattr(music_tool, '_last_search_results', [])
                        if search_results:
                            track = search_results[0]
                            play_query = f"{track.get('name', '')} {track.get('artist', '')}"
                            result = music_tool.play_music(query=play_query)
                            response = result.get("formatted", str(result))
                            self._store_tool_results("music", "play_music", "music",
                                {"results": [{"success": True, "result": result}]})
                            self._add_to_history("user", user_input)
                            self._add_to_history("assistant", response)
                            return AgentResponse(text=response, intent="music",
                                confidence=0.95, elapsed=time.time() - start_time)
                    else:
                        # "play love me not" = NEW song — let normal flow handle it
                        pass
                
                # ═══ SELECTION FROM SEARCH RESULTS ═══
                
                # Simple confirms: "yes", "sure"
                if input_lower.strip() in ["yes", "yeah", "yep", "sure", "ok", "go ahead"]:
                    search_results = getattr(music_tool, '_last_search_results', [])
                    if search_results:
                        track = search_results[0]
                        play_query = f"{track.get('name', '')} {track.get('artist', '')}"
                        result = music_tool.play_music(query=play_query)
                        response = result.get("formatted", str(result))
                        self._store_tool_results("music", "play_music", "music",
                            {"results": [{"success": True, "result": result}]})
                        self._add_to_history("user", user_input)
                        self._add_to_history("assistant", response)
                        return AgentResponse(text=response, intent="music",
                            confidence=0.95, elapsed=time.time() - start_time)
                
                # Selecting by number
                input_words_set = set(input_lower.split())
                if input_words_set & {"first", "second", "third", "1st", "2nd", "3rd", "1", "2", "3"}:
                    search_results = getattr(music_tool, '_last_search_results', [])
                    if search_results:
                        ordinals = {
                            "first": 0, "1st": 0, "1": 0,
                            "second": 1, "2nd": 1, "2": 1,
                            "third": 2, "3rd": 2, "3": 2,
                            "fourth": 3, "4th": 3, "4": 3,
                            "fifth": 4, "5th": 4, "5": 4,
                        }
                        index = 0
                        for word, idx in ordinals.items():
                            if word in input_words_set:
                                index = idx
                                break
                        try:
                            track = search_results[index]
                        except IndexError:
                            track = search_results[0]
                        play_query = f"{track.get('name', '')} {track.get('artist', '')}"
                        result = music_tool.play_music(query=play_query)
                        response = result.get("formatted", str(result))
                        self._store_tool_results("music", "play_music", "music",
                            {"results": [{"success": True, "result": result}]})
                        self._add_to_history("user", user_input)
                        self._add_to_history("assistant", response)
                        return AgentResponse(text=response, intent="music",
                            confidence=0.95, elapsed=time.time() - start_time)
                
                # "by [artist]" — specifying from results
                if " by " in input_lower:
                    search_results = getattr(music_tool, '_last_search_results', [])
                    matched = None
                    for sr in search_results:
                        if sr.get("artist", "").lower() in input_lower or sr.get("name", "").lower() in input_lower:
                            matched = sr
                            break
                    if matched:
                        play_query = f"{matched.get('name', '')} {matched.get('artist', '')}"
                        result = music_tool.play_music(query=play_query)
                        response = result.get("formatted", str(result))
                        self._store_tool_results("music", "play_music", "music",
                            {"results": [{"success": True, "result": result}]})
                        self._add_to_history("user", user_input)
                        self._add_to_history("assistant", response)
                        return AgentResponse(text=response, intent="music",
                            confidence=0.95, elapsed=time.time() - start_time)
                
                # Everything else — let normal processing handle it

        # ══════════════════════════════════════════════════════
        # GENERAL SHORT FOLLOW-UP HANDLER
        # Catches: "exactly?", "more?", "why?", "really?", 
        # "are you sure?", "what do you mean?", "explain", etc.
        # ══════════════════════════════════════════════════════
                # ═══════════════════════════════════════════════════════════
        # GENERAL FOLLOW-UP: User asks short question after tool use
        # "are you sure?", "what do you mean?", "explain", etc.
        # ═══════════════════════════════════════════════════════════
        if self._last_tool_results and len(input_lower.split()) <= 6:
            # ─── FIRST: Check if this could be a NEW command ───
            # Use fuzzy matching — check if ANY word in input STARTS WITH
            # a command keyword (catches typos like "recepi" → "recipe")
            new_command_words = [
                # Weather
                "weather", "temperature", "forecast", "rain", "sunny",
                # Email
                "email", "mail", "inbox", "gmail", "compose", "draft",
                # Calendar
                "calendar", "calender", "schedule", "meeting", "event", "appointment",
                # Reminders
                "remind", "reminder", "alarm",
                # Music
                "play", "pause", "resume", "skip", "stop", "next", "previous",
                "spotify", "playlist", "song", "album", "artist", "shuffle",
                "volume", "music",
                # News
                "news", "headline",
                # Math
                "calculate", "convert", "math",
                # Fun / Quotes
                "joke", "fun", "fact", "quote", "motivat", "inspir",
                "riddle", "roast", "tongue", "laugh",
                # Recipe
                "recipe", "recip", "cook", "meal", "ingredient", "cuisine",
                "healthy", "substitute", "pasta", "chicken", "dinner",
                "lunch", "breakfast", "food", "dish", "bake",
                # Entertainment
                "movie", "book", "show", "anime", "game", "podcast",
                "recommend", "suggest", "watch", "read", "review",
                "trending", "similar",
                # Code
                "code", "debug", "python", "javascript", "program",
                "script", "function", "regex", "sql", "optimize",
                # Documents
                "pdf", "document", "excel", "powerpoint", "word",
                "spreadsheet", "presentation", "slides",
                # Travel
                "trip", "flight", "hotel", "itinerary", "travel",
                # Maps
                "direction", "navigate", "route", "distance", "traffic",
                # Birthday
                "birthday",
                # Contacts
                "contact", "phone",
                # System
                "brightness", "shutdown", "restart", "mute",
                # Fitness
                "workout", "exercise", "fitness", "steps", "calories",
            ]

            # ─── FUZZY CHECK: Does any word START WITH a command keyword? ───
            input_words = input_lower.replace("'", "").replace("?", "").split()
            is_new_command = False
            for input_word in input_words:
                for cmd_word in new_command_words:
                    # Forward match: "recepi" starts with "recip"
                    if input_word.startswith(cmd_word[:4]) and len(input_word) >= 4:
                        is_new_command = True
                        break
                    # Exact match
                    if input_word == cmd_word:
                        is_new_command = True
                        break
                    # Reverse match: "recipe" starts with input_word
                    if cmd_word.startswith(input_word) and len(input_word) >= 4:
                        is_new_command = True
                        break
                if is_new_command:
                    break

            # ─── ALSO CHECK: Does the Router detect a clear intent? ───
            if not is_new_command:
                try:
                    quick_intent = self.router.classify(
                        " ".join(input_words), use_llm_fallback=False
                    )
                    if (quick_intent and
                        quick_intent.get("intent") != "conversation" and
                        quick_intent.get("confidence", 0) >= 0.4):
                        is_new_command = True
                        logger.debug(
                            f"Follow-up override: Router detected intent "
                            f"'{quick_intent['intent']}' with confidence "
                            f"{quick_intent['confidence']:.2f}"
                        )
                except Exception:
                    pass

            if not is_new_command:
                # This IS a genuine follow-up — answer using previous context
                prev_context = self._get_previous_context()
                recent_history = self._get_recent_history(6)

                history_text = ""
                if recent_history:
                    lines = []
                    for msg in recent_history:
                        role = "User" if msg["role"] == "user" else "Bruno"
                        content = msg["content"]
                        if "[Tool data:" in content:
                            content = content[:content.index("[Tool data:")]
                        lines.append(f"{role}: {content[:300]}")
                    history_text = "\n".join(lines)

                prompt = (
                    f"You are Bruno, a personal AI assistant for {settings.BRUNO_USER_NAME}.\n\n"
                    f"Recent conversation:\n{history_text}\n\n"
                    f"Previous tool results:\n{prev_context}\n\n"
                    f"The user now says: \"{user_input}\"\n\n"
                    f"This is a follow-up to the previous conversation. "
                    f"Answer their question using the context above. "
                    f"Be specific — use exact numbers, names, and details from the previous results. "
                    f"Keep it concise (1-3 sentences)."
                )

                system = self.llm.prompts.system_prompt(user_name=settings.BRUNO_USER_NAME)
                result = self.llm.chat(
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=0.7, max_tokens=200,
                )

                response_text = result["content"].strip()
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response_text)

                logger.info(f"General follow-up handled for: '{user_input}'")

                return AgentResponse(
                    text=response_text,
                    intent=self._last_intent or "conversation",
                    confidence=0.85,
                    elapsed=time.time() - start_time,
                )

        return None


    def _match_email_from_input(
        self, input_lower: str, emails: list
    ) -> Optional[Dict]:
        """Find which email the user is referring to from their input."""

        # Match by ordinal
        ordinals = {
            "first": 0, "1st": 0, "one": 0,
            "second": 1, "2nd": 1, "two": 1,
            "third": 2, "3rd": 2, "three": 2,
            "fourth": 3, "4th": 3, "four": 3,
            "fifth": 4, "5th": 4, "five": 4,
            "last": -1, "latest": 0, "recent": 0,
            "newest": 0, "oldest": -1,
        }
        for word, idx in ordinals.items():  
            if word in input_lower:
                try:
                    return emails[idx]
                except IndexError:
                    return emails[0]

        # Match by sender name
        for email in emails:
            sender = email.get("from", "").lower()
            for word in input_lower.split():
                if len(word) > 3 and word in sender:
                    return email

        # Match by subject keywords
        for email in emails:
            subject = email.get("subject", "").lower()
            for word in input_lower.split():
                if len(word) > 3 and word in subject:
                    return email

        # "yes" with only one unread email → pick that
        if any(w in input_lower for w in ["yes", "yeah", "yep", "sure", "ok"]):
            # Try unread first
            for email in emails:
                if email.get("unread", False):
                    return email
            # Default to first
            return emails[0] if emails else None

        return None
    
    

    # ════════════════════════════════════════════════════════
    # MAIN PROCESSING LOOP
    # ════════════════════════════════════════════════════════

    async def process(
        self,
        user_input: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_profile: str = "",
        relevant_memories: str = "",
    ) -> AgentResponse:
        """
        Process a user input through the full agent loop.
        Think → Plan → Act → Verify → Respond
        """
        start_time = time.time()

        if conversation_history is not None:
            self._conversation_history = conversation_history

        logger.info(f"Processing: '{user_input[:100]}'")

        try:
            # ─── HANDLE PENDING EMAIL REPLY FLOW ───
            if self._pending_reply:
                response = await self._handle_pending_reply(user_input)
                if response:
                    response.elapsed = time.time() - start_time
                    return response

            # ─── HANDLE PENDING CONFIRMATIONS ───
            if (self._pending_calendar_event or 
                self._pending_calendar_delete or 
                self._pending_calendar_move or
                self._pending_email_compose):
                response = await self._handle_confirmation(user_input)
                if response:
                    response.elapsed = time.time() - start_time
                    return response

            # ─── HANDLE PENDING PLAN CONFIRMATION ───
            if self._pending_plan:
                response = await self._handle_confirmation(user_input)
                if response:
                    response.elapsed = time.time() - start_time
                    return response
                
            # ─── HANDLE REMEMBER / RECALL COMMANDS ───
            if self._is_remember_command(user_input):
                return await self._handle_remember(user_input)
            if self._is_recall_command(user_input):
                return await self._handle_recall(user_input)
                
            # ─── DETECT FOLLOW-UP TO PREVIOUS RESULTS ───
            followup_response = await self._detect_followup(user_input)
            if followup_response:
                followup_response.elapsed = time.time() - start_time
                return followup_response

            # ─── BUILD CONTEXT ───
            previous_context = self._get_previous_context()
            full_context = relevant_memories or ""
            if previous_context:
                full_context = (
                    f"=== PREVIOUS INTERACTION DATA ===\n"
                    f"{previous_context}\n"
                    f"=== END PREVIOUS DATA ===\n\n"
                    f"{full_context}"
                )

            # ════════════════════════════════════
            # STEP 1: THINK (classify & reason)
            # ════════════════════════════════════

             # ── Handle bare playback commands (no song name) ──
                       # ── Handle bare playback commands (no song name) ──
            bare_input = user_input.strip().lower()
            bare_play_commands = {
                "play", "play music", "continue", "unpause",
                "go", "start", "continue playing", "keep playing",
                "play again", "start again", "start playing",
            }
            if bare_input in bare_play_commands:
                music_tool = self.tool_registry.get_tool("music") if self.tool_registry else None
                if music_tool:
                    result = music_tool.resume_music()
                    response = result.get("formatted", "▶️ Music resumed.")
                    self._last_tool_name = "music"
                    self._add_to_history("user", user_input)
                    self._add_to_history("assistant", response)
                    return AgentResponse(
                        text=response, intent="music",
                        confidence=1.0, elapsed=time.time() - start_time,
                    )

            # ── CONTEXT-AWARE TYPO CORRECTION FOR MUSIC ──
            # If user was just using music and types a short garbled word,
            # match it to the closest playback command
            if (self._last_tool_name == "music" and
                len(bare_input.split()) <= 2 and
                len(bare_input) <= 15):

                music_command = self._fuzzy_match_music_command(bare_input)
                if music_command:
                    music_tool = self.tool_registry.get_tool("music") if self.tool_registry else None
                    if music_tool:
                        result = None
                        if music_command == "next_track":
                            result = music_tool.next_track()
                        elif music_command == "previous_track":
                            result = music_tool.previous_track()
                        elif music_command == "pause_music":
                            result = music_tool.pause_music()
                        elif music_command == "resume_music":
                            result = music_tool.resume_music()
                        elif music_command == "current_track":
                            result = music_tool.current_track()
                        elif music_command == "toggle_shuffle":
                            result = music_tool.toggle_shuffle(query=user_input)
                        elif music_command == "toggle_repeat":
                            result = music_tool.toggle_repeat(query=user_input)

                        if result:
                            response = result.get("formatted", str(result))
                            self._add_to_history("user", user_input)
                            self._add_to_history("assistant", response)
                            self._store_tool_results("music", music_command, "music",
                                {"results": [{"success": True, "result": result}]})
                            return AgentResponse(
                                text=response, intent="music",
                                confidence=0.95, elapsed=time.time() - start_time,
                            )

            intent_result = self.router.classify(user_input)
            if not intent_result:
                intent_result = {"intent": "conversation", "confidence": 0.3, "method": "fallback"}
            intent = intent_result["intent"]
            intent_confidence = intent_result["confidence"]

            logger.info(
                f"Intent: {intent} (confidence={intent_confidence:.2f}, "
                f"method={intent_result['method']})"
            )

            # ─── CHECK: IS THIS A NEW EMAIL COMPOSE? ───
            if self._is_email_compose_request(user_input, intent):
                return await self._handle_email_compose(user_input)
            
            # ─── CHECK: IS THIS A REPLY REQUEST? ───
            if self._is_reply_request(user_input, intent):
                return await self._handle_reply_flow(user_input)
            
            # ─── CHECK: CALENDAR SMART REQUESTS? ───
            if self._is_calendar_add_request(user_input):
                return await self._handle_calendar_add(user_input)
            if self._is_calendar_delete_request(user_input):
                return await self._handle_calendar_delete(user_input)
            if self._is_calendar_move_request(user_input):
                return await self._handle_calendar_move(user_input)

                 # ─── CONVERSATION: Skip tools entirely ───
            if intent == "conversation":
                self._add_to_history("user", user_input)
                response_text = self._conversational_response(
                    user_input, user_profile, full_context,
                )
                self._add_to_history("assistant", response_text)
                return AgentResponse(
                    text=response_text, intent="conversation",
                    confidence=intent_confidence,
                    elapsed=time.time() - start_time,
                )
            
            # ─── TRIP PLANNING: Multi-tool orchestration ───
            if (intent == "trip_planning" or
                (intent == "travel" and
                 TripPlanner.is_trip_planning_request(user_input))):
                return await self._handle_trip_planning(user_input, user_profile)

            # ─── TRIP CONFLICT RESOLUTION ───
            if self._pending_trip_conflicts:
                input_lower_check = user_input.lower().strip()
                if any(w in input_lower_check for w in [
                    "yes", "yeah", "sure", "ok", "reschedule", "cancel",
                    "move them", "clear them", "go ahead",
                ]):
                    return await self._handle_trip_conflict_resolution(user_input)
                elif any(w in input_lower_check for w in [
                    "no", "nah", "nope", "skip", "leave them", "keep them",
                ]):
                    self._pending_trip_conflicts = False
                    self._add_to_history("user", user_input)
                    response = "No problem, I'll leave your calendar as is. Have a great trip! ✈️"
                    self._add_to_history("assistant", response)
                    return AgentResponse(
                        text=response, intent="trip_planning",
                        confidence=0.95, elapsed=time.time() - start_time,
                    )

            # Get available tools
            available_tools = self._get_available_tools()

            # Get available tools
            available_tools = self._get_available_tools()

            # ─── QUICK REASONING ───
            reasoning = self.chain_of_thought.quick_reason(
                user_input, available_tools
            )

            # ─── FULL REASONING ───
            if reasoning is None:
                reasoning = self.chain_of_thought.reason(
                    user_input=user_input,
                    available_tools=available_tools,
                    conversation_history=self._conversation_history,
                    user_profile=user_profile,
                    relevant_memories=full_context,
                )

            # ─── CLARIFICATION ───
            if reasoning.get("needs_clarification"):
                question = reasoning.get(
                    "clarification_question",
                    "Could you clarify what you mean?"
                )
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", question)
                return AgentResponse(
                    text=question, intent=intent,
                    confidence=reasoning.get("confidence", 0.5),
                    elapsed=time.time() - start_time,
                )

            # ════════════════════════════════════
            # STEP 2: PLAN
            # ════════════════════════════════════

                        # ═══════════════════════════════════════════════════════════
            # Intents where tool_selector has precise keyword-based
            # action classification — ALWAYS prefer it over LLM reasoning
            # (LLM often picks wrong action names like list_playlists
            #  instead of play_playlist)
            # ═══════════════════════════════════════════════════════════
            precise_intents = {
                "music", "weather", "email", "calendar",
                "reminder", "news", "calculate", "fun", "maps",
                "document", "birthday", "code", "recipe",
                "entertainment", "travel",
            }

            tool_selection = None

            if intent in precise_intents:
                tool_selection = self.tool_selector.select_tools(
                    user_input=user_input, intent=intent,
                )
                logger.debug(f"Tool selection (precise path): {tool_selection}")

            if (not tool_selection or not tool_selection.get("tool_calls")):
                if reasoning.get("tools_needed"):
                    tool_selection = {
                        "needs_tool": True,
                        "tool_calls": [
                            {
                                "tool": step.get("tool", ""),
                                "action": step.get("action", ""),
                                "params": step.get("params", {}),
                                "needs_confirmation": step.get("needs_confirmation", False),
                            }
                            for step in reasoning.get("execution_plan", [])
                        ],
                    }
                    logger.debug(f"Tool selection (reasoning path): {tool_selection}")
                else:
                    tool_selection = self.tool_selector.select_tools(
                        user_input=user_input, intent=intent,
                    )
                    logger.debug(f"Tool selection (fallback path): {tool_selection}")

            # ── Prevent reasoning from overriding precise tool_selection in planner ──
            if intent in precise_intents and tool_selection and tool_selection.get("tool_calls"):
                if reasoning:
                    reasoning = dict(reasoning)
                    reasoning.pop("execution_plan", None)
                    reasoning.pop("tools_needed", None)
                    logger.debug("Cleared reasoning execution_plan — using precise tool_selection")


            plan = self.planner.create_plan(
                user_input=user_input, intent=intent,
                reasoning=reasoning, tool_selection=tool_selection,
            )

            logger.info(f"Plan: {plan}")

            # ─── CONFIRMATION ───
            confirmation_msg = self.planner.should_confirm(plan)
            if confirmation_msg:
                self._pending_plan = plan
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", confirmation_msg)
                return AgentResponse(
                    text=confirmation_msg, intent=intent, plan=plan,
                    needs_confirmation=True,
                    confirmation_message=confirmation_msg,
                    confidence=plan.confidence,
                    elapsed=time.time() - start_time,
                )

            # ════════════════════════════════════
            # STEP 3: ACT
            # ════════════════════════════════════

            execution_result = None
            if plan.steps:
                execution_result = await self.executor.execute_plan(plan)
                logger.info(f"Execution: {execution_result['summary']}")

                if execution_result.get("results"):
                    primary_tool = plan.steps[0].get("tool", "") if plan.steps else ""
                    primary_action = plan.steps[0].get("action", "") if plan.steps else ""
                    self._store_tool_results(
                        primary_tool, primary_action, intent, execution_result,
                    )

            # ════════════════════════════════════
            # STEP 5: RESPOND
            # ════════════════════════════════════

            response_text = await self._generate_response(
                user_input=user_input, intent=intent, plan=plan,
                execution_result=execution_result, reasoning=reasoning,
                user_profile=user_profile, relevant_memories=full_context,
            )

            # Update history
            self._add_to_history("user", user_input)
            if execution_result and execution_result.get("results"):
                result_summary = self._summarize_results_for_history(execution_result)
                history_content = f"{response_text}\n[Tool data: {result_summary}]" if result_summary else response_text
                self._add_to_history("assistant", history_content)
            else:
                self._add_to_history("assistant", response_text)

            elapsed = time.time() - start_time
            logger.info(f"Response generated in {elapsed:.2f}s")

            return AgentResponse(
                text=response_text, intent=intent,
                tool_results=execution_result.get("results", []) if execution_result else [],
                plan=plan, confidence=plan.confidence, elapsed=elapsed,
            )

        except Exception as e:
            logger.error(f"Agent processing error: {e}", exc_info=True)
            error_text = "I ran into an issue processing that. Could you try rephrasing?"
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", error_text)
            return AgentResponse(
                text=error_text, intent="error", confidence=0.0,
                elapsed=time.time() - start_time,
            )

    def process_sync(
        self, user_input: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_profile: str = "", relevant_memories: str = "",
    ) -> AgentResponse:
        """Synchronous wrapper for process()."""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(
                        asyncio.run,
                        self.process(user_input, conversation_history,
                                     user_profile, relevant_memories),
                    )
                    return future.result()
            return loop.run_until_complete(
                self.process(user_input, conversation_history,
                             user_profile, relevant_memories)
            )
        except RuntimeError:
            return asyncio.run(
                self.process(user_input, conversation_history,
                             user_profile, relevant_memories)
            )

    # ════════════════════════════════════════════════════════
    # SMART PARAMETER INJECTION
    # ════════════════════════════════════════════════════════

    def _inject_params_from_context(
        self, tool_call: Dict, previous_results: Dict, user_input: str,
    ):
        """Inject parameters from previous results into tool calls."""
        action = tool_call.get("action", "")
        params = tool_call.get("params", {})
        user_lower = user_input.lower()

        # Email context
        emails = previous_results.get("emails", [])
        if emails and not params.get("message_id"):
            matched_email = None

            ordinals = {
                "first": 0, "1st": 0, "second": 1, "2nd": 1,
                "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
                "fifth": 4, "5th": 4, "last": -1, "latest": 0,
                "recent": 0, "newest": 0,
            }
            for word, idx in ordinals.items():
                if word in user_lower:
                    try:
                        matched_email = emails[idx]
                    except IndexError:
                        matched_email = emails[0]
                    break

            if not matched_email:
                for email in emails:
                    sender = email.get("from", "").lower()
                    for word in user_lower.split():
                        if len(word) > 3 and word in sender:
                            matched_email = email
                            break
                    if matched_email:
                        break

            if not matched_email:
                for email in emails:
                    subject = email.get("subject", "").lower()
                    for word in user_lower.split():
                        if len(word) > 3 and word in subject:
                            matched_email = email
                            break
                    if matched_email:
                        break

            if not matched_email and action in (
                "reply_email", "delete_email", "read_email_full",
            ):
                matched_email = emails[0]

            if matched_email:
                params["message_id"] = matched_email.get("id", "")
                params["from_sender"] = matched_email.get("from", "")
                params["subject"] = matched_email.get("subject", "")
                logger.info(f"Injected email context: id={matched_email.get('id', '')[:20]}...")

        tool_call["params"] = params

    def _summarize_results_for_history(self, execution_result: Dict[str, Any]) -> str:
        """Create compact summary of tool results for history."""
        results = execution_result.get("results", [])
        summaries = []
        for r in results:
            if not r.get("success"):
                continue
            data = r.get("result", {})
            if not isinstance(data, dict):
                continue

            if "emails" in data:
                emails = data["emails"]
                strs = [f"#{i} id={e.get('id','?')[:15]} from='{e.get('from','?')}' subj='{e.get('subject','?')}'"
                        for i, e in enumerate(emails, 1)]
                summaries.append(f"Emails: {'; '.join(strs)}")
            elif "formatted" in data:
                summaries.append(data["formatted"][:200])

        return " | ".join(summaries) if summaries else ""

    # ════════════════════════════════════════════════════════
    # RESPONSE GENERATION
    # ════════════════════════════════════════════════════════

    async def _generate_response(
        self, user_input: str, intent: str, plan: ExecutionPlan,
        execution_result: Optional[Dict[str, Any]],
        reasoning: Dict[str, Any], user_profile: str = "",
        relevant_memories: str = "",
    ) -> str:
        """Generate a natural language response."""
        if not plan.steps:
            return self._conversational_response(
                user_input, user_profile, relevant_memories,
            )

        if execution_result:
            return self._build_tool_response(
                user_input, intent, execution_result,
                plan.response_template or reasoning.get("response_template"),
            )

        return self._conversational_response(
            user_input, user_profile, relevant_memories,
        )

    def _conversational_response(
        self, user_input: str, user_profile: str = "",
        relevant_memories: str = "",
    ) -> str:
        """Pure conversational response — grounded, no hallucination."""
        from datetime import datetime as dt
        now = dt.now()
        
        # Build grounding context
        grounding = (
            f"CURRENT DATE/TIME: {now.strftime('%A, %B %d, %Y at %I:%M %p')}\n"
            f"USER NAME: {settings.BRUNO_USER_NAME}\n"
        )
        
        if user_profile:
            grounding += f"\nUSER PROFILE:\n{user_profile}\n"
        
        if relevant_memories:
            grounding += f"\nRELEVANT MEMORIES:\n{relevant_memories}\n"
        
        grounding += (
            "\nCRITICAL RULES:\n"
            "- ONLY mention facts you see in USER PROFILE or RELEVANT MEMORIES above\n"
            "- Do NOT invent flights, appointments, meetings, or events\n"
            "- Do NOT make up weather forecasts or travel plans\n"
            "- If you have no context, just greet naturally and ask how you can help\n"
            "- Keep it short (1-2 sentences for greetings)\n"
        )

        system_prompt = self.llm.prompts.system_prompt(
            user_name=settings.BRUNO_USER_NAME,
            user_profile=grounding,
            relevant_memories="",
        )
        messages = self.llm.prompts.format_chat_messages(
            system_prompt=system_prompt,
            conversation_history=self._get_recent_history(),
            user_input=user_input,
        )
        result = self.llm.chat(messages=messages)
        return result["content"].strip()

    def _build_tool_response(
        self, user_input: str, intent: str,
        execution_result: Dict[str, Any],
        response_template: Optional[str] = None,
    ) -> str:
        """Build response after tool execution — FOCUSED on results only."""
        results = execution_result.get("results", [])
        errors = execution_result.get("errors", [])

        # ── Extract ONLY successful tool results ──
        results_text = ""
        has_real_data = False
        
        for r in results:
            if r.get("success"):
                result_data = r.get("result", "")
                if isinstance(result_data, dict):
                    # Use formatted version if available (most tools provide this)
                    if "formatted" in result_data:
                        results_text += result_data["formatted"] + "\n"
                        has_real_data = True
                    else:
                        # Filter out internal keys
                        clean_data = {
                            k: v for k, v in result_data.items()
                            if k not in ("raw_result", "html", "previous_result")
                            and v  # skip empty values
                        }
                        if clean_data:
                            results_text += json.dumps(clean_data, indent=2, default=str) + "\n"
                            has_real_data = True
                elif result_data:
                    results_text += str(result_data) + "\n"
                    has_real_data = True
            else:
                error_msg = r.get('error', 'Unknown error')
                results_text += f"Error: {error_msg}\n"

        # If we have formatted data, we can sometimes just return it directly
        # (for simple weather, calculator, etc.)
                # ── Tools that should pass formatted output directly ──
        # For these, the tool's formatted text IS the response.
        # Don't let LLM rephrase jokes, recipes, code, etc.
        direct_pass_intents = {
            "weather", "calculate", "reminder", "news", "music",
            "fun", "recipe", "code", "entertainment", "quotes",
            "maps", "birthday", "contacts", "document", "travel",
            "trip_planning",
        }

        # Some tools produce self-contained content (jokes, code, recipes)
        # that should NEVER be rephrased by the LLM
        verbatim_intents = {
            "fun", "quotes", "code", "recipe", "entertainment",
            "document", "birthday", "maps", "music", "reminder",
            "calculate", "weather", "news", "contacts", "travel",
            "trip_planning",
        }

        if has_real_data and intent in verbatim_intents:
            # Return the formatted text EXACTLY as-is
            for r in results:
                if r.get("success") and isinstance(r.get("result"), dict):
                    formatted = r["result"].get("formatted", "")
                    if formatted and len(formatted) > 5:
                        return formatted

        if has_real_data and intent in direct_pass_intents:
            # For simple tools, try to build a quick natural response
            for r in results:
                if r.get("success") and isinstance(r.get("result"), dict):
                    formatted = r["result"].get("formatted", "")
                    if formatted and len(formatted) > 10:
                        # Let LLM make it natural but ONLY using this data
                        prompt = (
                            f"You are Bruno, assistant to {settings.BRUNO_USER_NAME}.\n"
                            f"User asked: \"{user_input}\"\n"
                            f"Here is the result:\n{formatted}\n\n"
                            f"Present this information naturally in 1-3 sentences. "
                            f"ONLY use the data above. Do NOT add any other information. "
                            f"Do NOT mention previous conversations or other topics."
                        )
                        
                        result = self.llm.chat(
                            messages=[{"role": "user", "content": prompt}],
                            temperature=0.5, max_tokens=200,
                        )
                        return result["content"].strip()

        # For complex results, provide more context
        prompt = (
            f"You are Bruno, assistant to {settings.BRUNO_USER_NAME}.\n"
            f"User asked: \"{user_input}\"\n\n"
            f"Tool results:\n{results_text}\n\n"
        )
        
        if errors:
            prompt += f"Errors encountered:\n" + "\n".join(errors) + "\n\n"
        
        if response_template:
            prompt += f"Style: {response_template}\n\n"

        prompt += (
            "Generate a concise natural response (1-3 sentences). "
            "IMPORTANT: ONLY discuss the tool results shown above. "
            "Do NOT mention any previous conversations, emails, or calendar events "
            "unless they appear in the tool results. "
            "Do NOT invent or hallucinate any information."
        )

        result = self.llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5, max_tokens=256,
        )
        return result["content"].strip()

    # ════════════════════════════════════════════════════════
    # CONFIRMATION HANDLING
    # ════════════════════════════════════════════════════════

    async def _handle_confirmation(self, user_input: str) -> Optional[AgentResponse]:
        """Handle pending plan confirmation."""
        input_lower = user_input.lower().strip()
        plan = self._pending_plan

        # ─── CALENDAR ADD CONFIRMATION ───
        if self._pending_calendar_event:
            affirmative = any(w in input_lower for w in [
                "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead",
                "do it", "confirm", "proceed", "yup", "ye", "ya",
                "alright", "absolutely", "please", "pls",
            ])
            if affirmative:
                event_data = self._pending_calendar_event
                self._pending_calendar_event = None
                calendar_tool = self.tool_registry.get_tool("calendar") if self.tool_registry else None
                if calendar_tool:
                    result = calendar_tool.add_event(**event_data)
                    response = result.get("formatted", "Event added!")
                    if result.get("error"):
                        response = f"Failed to add event: {result['error']}"
                else:
                    response = "Calendar isn't available."
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response)
                return AgentResponse(text=response, intent="calendar", confidence=0.95)
            else:
                self._pending_calendar_event = None
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", "Alright, cancelled.")
                return AgentResponse(text="Alright, cancelled.", intent="cancelled")

        # ─── CALENDAR DELETE CONFIRMATION ───
        if self._pending_calendar_delete:
            affirmative = any(w in input_lower for w in [
                "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead",
                "do it", "confirm", "yup", "ye", "ya",
            ])
            if affirmative:
                event_id = self._pending_calendar_delete
                event_name = self._pending_calendar_delete_name
                self._pending_calendar_delete = ""
                self._pending_calendar_delete_name = ""
                calendar_tool = self.tool_registry.get_tool("calendar") if self.tool_registry else None
                if calendar_tool:
                    result = calendar_tool.delete_event(event_id=event_id)
                    response = result.get("formatted", f"'{event_name}' deleted!")
                    if result.get("error"):
                        response = f"Failed to delete: {result['error']}"
                else:
                    response = "Calendar isn't available."
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response)
                return AgentResponse(text=response, intent="calendar", confidence=0.95)
            else:
                self._pending_calendar_delete = ""
                self._pending_calendar_delete_name = ""
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", "Alright, kept the event.")
                return AgentResponse(text="Alright, kept the event.", intent="cancelled")
            
                        # ─── EMAIL COMPOSE CONFIRMATION ───
        if self._pending_email_compose:
            # ── Order matters: check cancel FIRST, then changes, then send ──
            
            # CANCEL check
            cancel_words = ["cancel", "nevermind", "never mind", "stop", 
                           "abort", "don't send", "forget it", "scrap"]
            wants_cancel = any(w in input_lower for w in cancel_words)
            # Only cancel if it's a short cancellation, not instructions
            if wants_cancel and len(input_lower.split()) < 8:
                self._pending_email_compose = None
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", "Email cancelled.")
                return AgentResponse(text="Email cancelled.", intent="cancelled")
            
            # CHANGE/REWRITE check — this must come BEFORE send check
            # If the message is long (instructions) or starts with "no", it's a change request
            starts_with_no = input_lower.startswith("no") or input_lower.startswith("nah") or input_lower.startswith("nope")
            
            change_words = ["change", "edit", "modify", "update", "fix",
                           "different", "rewrite", "shorter", "longer",
                           "more formal", "more casual", "not like", 
                           "instead", "actually", "make it", "draft",
                           "personally", "personal", "reword", "redo"]
            has_change_word = any(w in input_lower for w in change_words)
            
            # If starts with "no" OR has change words OR is a long message with instructions
            is_change_request = (
                starts_with_no or 
                has_change_word or 
                (len(input_lower.split()) > 8 and not input_lower.strip() in [
                    "yes", "yeah", "ok", "sure", "send", "send it", "go ahead"
                ])
            )
            
            if is_change_request:
                email_data = self._pending_email_compose
                current_body = email_data["body"]
                
                modify_prompt = (
                    f"You previously wrote this email:\n"
                    f"To: {email_data.get('recipient_name', email_data['to'])}\n"
                    f"Subject: {email_data['subject']}\n"
                    f"Body: \"{current_body}\"\n\n"
                    f"The user's feedback/instructions: \"{user_input}\"\n\n"
                    f"Rewrite the ENTIRE email body based on the user's instructions.\n"
                    f"Key changes requested:\n"
                    f"- Pay close attention to what the user is asking to change\n"
                    f"- If they say it's for a person (not a team), write personally\n"
                    f"- If they mention a location (like 'at my home'), include it\n"
                    f"- Keep the same subject unless they ask to change it\n"
                    f"Write ONLY the new email body. No 'Subject:' prefix.\n"
                    f"Sender's name: {settings.BRUNO_USER_NAME}"
                )
                
                result = self.llm.chat(
                    messages=[{"role": "user", "content": modify_prompt}],
                    temperature=0.7,
                    max_tokens=400,
                )
                
                new_body = result["content"].strip()
                for prefix in ["Subject:", "Email:", "Body:", "To:", "Re:"]:
                    if new_body.startswith(prefix):
                        new_body = new_body[len(prefix):].strip()
                new_body = new_body.strip('"').strip("'").strip()
                
                self._pending_email_compose["body"] = new_body
                
                # Check if user also wants to change subject
                if "subject" in input_lower:
                    subject_prompt = (
                        f"The user wants to change the email subject.\n"
                        f"Old subject: {email_data['subject']}\n"
                        f"User instructions: \"{user_input}\"\n"
                        f"Write ONLY the new subject line, nothing else."
                    )
                    subj_result = self.llm.chat(
                        messages=[{"role": "user", "content": subject_prompt}],
                        temperature=0.3,
                        max_tokens=50,
                    )
                    new_subject = subj_result["content"].strip().strip('"').strip("'")
                    if new_subject:
                        self._pending_email_compose["subject"] = new_subject
                
                display_to = email_data.get("recipient_name", email_data["to"])
                response = (
                    f"Updated email:\n\n"
                    f"📧 **To:** {display_to} ({email_data['to']})\n"
                    f"📌 **Subject:** {self._pending_email_compose['subject']}\n\n"
                    f"\"{new_body}\"\n\n"
                    f"Should I send this, or any more changes?"
                )
                
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response)
                return AgentResponse(
                    text=response, intent="email_compose",
                    needs_confirmation=True, confidence=0.9,
                )
            
            # SEND check — only reached if NOT a change request
            affirmative = any(w in input_lower for w in [
                "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead",
                "do it", "confirm", "proceed", "yup", "ye", "ya",
                "send", "send it", "alright", "absolutely", "please",
                "pls", "looks good", "perfect", "lgtm", "ship it",
            ])
            
            if affirmative:
                email_data = self._pending_email_compose
                self._pending_email_compose = None
                
                gmail_tool = self.tool_registry.get_tool("gmail") if self.tool_registry else None
                if not gmail_tool:
                    return AgentResponse(text="Gmail isn't available.", intent="error")
                
                result = gmail_tool.send_email(
                    to=email_data["to"],
                    subject=email_data["subject"],
                    body=email_data["body"],
                )
                
                if result.get("success"):
                    display_to = email_data.get("recipient_name", email_data["to"])
                    response = f"✅ Email sent to {display_to} — '{email_data['subject']}'!"
                else:
                    response = f"Failed to send: {result.get('error', 'Unknown error')}"
                
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response)
                return AgentResponse(text=response, intent="email", confidence=0.95)
            
            # Neither clear send nor clear cancel — treat as instructions
            # This catches edge cases
            self._add_to_history("user", user_input)
            msg = "Would you like me to send this email, make changes, or cancel?"
            self._add_to_history("assistant", msg)
            return AgentResponse(text=msg, intent="email_compose", needs_confirmation=True)

        # ─── CALENDAR MOVE CONFIRMATION ───
        if self._pending_calendar_move:
            affirmative = any(w in input_lower for w in [
                "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead",
                "do it", "confirm", "yup", "ye", "ya", "sounds good",
            ])
            if affirmative:
                move_data = self._pending_calendar_move
                self._pending_calendar_move = None
                calendar_tool = self.tool_registry.get_tool("calendar") if self.tool_registry else None
                if calendar_tool:
                    calendar_tool.delete_event(event_id=move_data["event_id"])
                    result = calendar_tool.add_event(
                        title=move_data["title"],
                        date=move_data["new_date"],
                        time_str=move_data["new_time"],
                    )
                    response = result.get("formatted", "Event rescheduled!")
                    if result.get("error"):
                        response = f"Failed to reschedule: {result['error']}"
                else:
                    response = "Calendar isn't available."
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", response)
                return AgentResponse(text=response, intent="calendar", confidence=0.95)
            else:
                self._pending_calendar_move = None
                self._add_to_history("user", user_input)
                self._add_to_history("assistant", "Alright, kept the original time.")
                return AgentResponse(text="Alright, kept the original time.", intent="cancelled")

        affirmative = any(
            w in input_lower for w in [
                "yes", "yeah", "yep", "sure", "ok", "okay", "go ahead",
                "do it", "confirm", "proceed", "yup", "ye", "ya", "yess",
                "alright", "absolutely", "definitely", "please", "pls",
            ]
        )
        negative = any(
            w in input_lower for w in [
                "no", "nah", "nope", "cancel", "don't", "stop",
                "nevermind", "never mind", "abort",
            ]
        )

        if affirmative and plan:
            self._pending_plan = None
            previous_results = self._get_previous_results_for_tool()
            if previous_results:
                for step in plan.steps:
                    if "params" not in step:
                        step["params"] = {}
                    step["params"]["previous_result"] = previous_results
                    self._inject_params_from_context(
                        step, previous_results,
                        self._get_last_user_input() or user_input,
                    )

            execution_result = await self.executor.execute_plan(plan)
            if execution_result.get("results"):
                primary_tool = plan.steps[0].get("tool", "") if plan.steps else ""
                primary_action = plan.steps[0].get("action", "") if plan.steps else ""
                self._store_tool_results(
                    primary_tool, primary_action, plan.intent, execution_result,
                )

            response_text = await self._generate_response(
                "[confirmed]", plan.intent, plan, execution_result, {},
            )
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", response_text)
            return AgentResponse(
                text=response_text, intent=plan.intent,
                tool_results=execution_result.get("results", []), plan=plan,
            )

        elif negative:
            self._pending_plan = None
            self._add_to_history("user", user_input)
            self._add_to_history("assistant", "Alright, cancelled.")
            return AgentResponse(text="Alright, cancelled.", intent="cancelled")

        self._pending_plan = None
        return None

    # ════════════════════════════════════════════════════════
    # CONVERSATION HISTORY
    # ════════════════════════════════════════════════════════

    def _add_to_history(self, role: str, content: str):
        self._conversation_history.append({"role": role, "content": content})
        max_messages = settings.memory.max_short_term_messages
        if len(self._conversation_history) > max_messages:
            self._conversation_history = self._conversation_history[-max_messages:]

    def _get_recent_history(self, max_messages: int = 10) -> List[Dict[str, str]]:
        return self._conversation_history[-max_messages:]

    def _get_last_user_input(self) -> Optional[str]:
        for msg in reversed(self._conversation_history):
            if msg["role"] == "user":
                return msg["content"]
        return None

    def get_conversation_history(self) -> List[Dict[str, str]]:
        return list(self._conversation_history)

    def clear_history(self):
        self._conversation_history.clear()
        self._last_tool_results.clear()
        self._last_tool_name = ""
        self._last_tool_action = ""
        self._last_intent = ""
        self._tool_result_history.clear()
        self._pending_reply = None
        self._pending_calendar_event = None
        self._pending_calendar_delete = ""
        self._pending_calendar_delete_name = ""
        self._pending_calendar_move = None
        self._pending_email_compose = None
        logger.info("History and tool memory cleared")

    def _get_available_tools(self) -> List[str]:
        if self.tool_registry:
            return self.tool_registry.list_tools()
        return [n for n, e in settings.tools_config.enabled_tools.items() if e]