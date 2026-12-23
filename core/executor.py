"""
BRUNO — Plan Executor
Executes multi-step plans, handles errors, retries, and rollback.
"""

import asyncio
import traceback
from typing import Optional, Dict, Any, Callable

from config.logging_config import get_logger
from core.planner import ExecutionPlan

logger = get_logger("core.executor")


class StepResult:
    """Result of a single execution step."""

    def __init__(
        self,
        step_number: int,
        tool: str,
        action: str,
        success: bool,
        result: Any = None,
        error: Optional[str] = None,
    ):
        self.step_number = step_number
        self.tool = tool
        self.action = action
        self.success = success
        self.result = result
        self.error = error

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step": self.step_number,
            "tool": self.tool,
            "action": self.action,
            "success": self.success,
            "result": self.result,
            "error": self.error,
        }


class Executor:
    """
    Executes plans step by step.
    
    Features:
    - Sequential execution with dependency tracking
    - Error handling per step
    - Result passing between steps
    - Confirmation callbacks
    - Rollback support (where possible)
    - Fuzzy action name matching (handles LLM imprecision)
    """

    def __init__(self, tool_registry=None):
        """
        Args:
            tool_registry: ToolRegistry to find and invoke tools
        """
        self.tool_registry = tool_registry
        self._confirmation_callback: Optional[Callable] = None
        logger.info("Executor initialized")

    def set_confirmation_callback(self, callback: Callable):
        """
        Set a callback for confirming actions.
        callback(message: str) -> bool
        """
        self._confirmation_callback = callback

    async def execute_plan(
        self, plan: ExecutionPlan
    ) -> Dict[str, Any]:
        """
        Execute a full plan.
        
        Args:
            plan: ExecutionPlan to execute
        
        Returns:
            {
                "success": bool,
                "results": [StepResult, ...],
                "summary": str,
                "errors": [str, ...]
            }
        """
        if not plan.steps:
            return {
                "success": True,
                "results": [],
                "summary": "No actions needed.",
                "errors": [],
            }

        plan.status = "executing"
        results = []
        errors = []
        step_outputs = {}  # Store outputs for dependent steps

        logger.info(
            f"Executing plan: {plan.intent} ({plan.step_count} steps)"
        )

        for step in plan.steps:
            step_num = step.get("step", len(results) + 1)
            tool_name = step.get("tool", "")
            action = step.get("action", "")
            params = dict(step.get("params", {}))
            depends_on = step.get("depends_on")
            needs_confirmation = step.get("needs_confirmation", False)


            logger.debug(
                f"Step {step_num}: {tool_name}.{action} "
                f"(depends_on={depends_on}, confirm={needs_confirmation})"
            )

            # ─── CHECK DEPENDENCY ───
            if depends_on and depends_on in step_outputs:
                prev_result = step_outputs[depends_on]
                if prev_result and isinstance(prev_result, dict):
                    params["previous_result"] = prev_result

            # ─── CONFIRMATION ───
            if needs_confirmation:
                confirmed = await self._confirm(
                    f"Execute {tool_name}.{action}?"
                )
                if not confirmed:
                    logger.info(f"Step {step_num} cancelled by user")
                    results.append(StepResult(
                        step_number=step_num,
                        tool=tool_name,
                        action=action,
                        success=False,
                        error="Cancelled by user",
                    ))
                    # Don't stop — skip this step, continue with others
                    continue

            # ─── EXECUTE STEP ───
            step_result = await self._execute_step(
                tool_name=tool_name,
                action=action,
                params=params,
            )

            step_result.step_number = step_num
            results.append(step_result)
            plan.results.append(step_result.to_dict())

            if step_result.success:
                step_outputs[step_num] = step_result.result
                logger.debug(f"Step {step_num} succeeded")
            else:
                errors.append(
                    f"Step {step_num} ({tool_name}.{action}): {step_result.error}"
                )
                logger.warning(f"Step {step_num} failed: {step_result.error}")

                # For dependent chains, stop if a step fails
                has_dependents = any(
                    s.get("depends_on") == step_num for s in plan.steps
                )
                if has_dependents:
                    logger.warning(
                        f"Stopping execution: step {step_num} failed "
                        f"and has dependent steps"
                    )
                    break

        # ─── BUILD SUMMARY ───
        total = len(results)
        succeeded = sum(1 for r in results if r.success)
        failed = total - succeeded

        if failed == 0:
            plan.status = "completed"
            summary = f"All {total} steps completed successfully."
        elif succeeded > 0:
            plan.status = "partial"
            summary = f"{succeeded}/{total} steps completed. {failed} failed."
        else:
            plan.status = "failed"
            summary = f"All {total} steps failed."

        logger.info(f"Plan execution: {summary}")

        return {
            "success": failed == 0,
            "results": [r.to_dict() for r in results],
            "summary": summary,
            "errors": errors,
        }

    async def _execute_step(
        self,
        tool_name: str,
        action: str,
        params: Dict[str, Any],
    ) -> StepResult:
        """Execute a single step using the tool registry."""
        try:
            # ─── GET TOOL FROM REGISTRY ───
            if self.tool_registry is None:
                return StepResult(
                    step_number=0,
                    tool=tool_name,
                    action=action,
                    success=False,
                    error="No tool registry available",
                )

            tool = self.tool_registry.get_tool(tool_name)
            if tool is None:
                return StepResult(
                    step_number=0,
                    tool=tool_name,
                    action=action,
                    success=False,
                    error=f"Tool '{tool_name}' not found",
                )

            # ─── INVOKE TOOL ───
            result = await self._invoke_tool(tool, action, params)

            return StepResult(
                step_number=0,
                tool=tool_name,
                action=action,
                success=True,
                result=result,
            )

        except Exception as e:
            logger.error(
                f"Step execution error ({tool_name}.{action}): "
                f"{traceback.format_exc()}"
            )
            return StepResult(
                step_number=0,
                tool=tool_name,
                action=action,
                success=False,
                error=str(e),
            )

    # ════════════════════════════════════════════════════════
    # FUZZY ACTION MATCHING
    # ════════════════════════════════════════════════════════

    def _resolve_action(self, tool: Any, action: str) -> str:
        """
        Fuzzy-match action names so the LLM doesn't need to be exact.
        Three-level matching: exact aliases → keyword scoring → fuzzy fallback.
        """
        available = list(tool.actions.keys())
        if action in available:
            return action

        # ═══════════════════════════════════════════
        # LEVEL 1: EXACT ALIASES (string → string)
        # ═══════════════════════════════════════════
        aliases = {
            # ── Gmail ──
            "read_email": "read_emails",
            "read": "read_emails",
            "read_mail": "read_emails",
            "read_mails": "read_emails",
            "check_email": "read_emails",
            "check_emails": "read_emails",
            "check_mail": "read_emails",
            "get_emails": "read_emails",
            "get_email": "read_emails",
            "get_mail": "read_emails",
            "inbox": "read_emails",
            "fetch_emails": "read_emails",
            "fetch_email": "read_emails",
            "show_emails": "read_emails",
            "show_email": "read_emails",
            "list_emails": "read_emails",
            "list_email": "read_emails",
            "list_mail": "read_emails",
            "view_emails": "read_emails",
            "view_email": "read_emails",
            "get_inbox": "read_emails",
            "compose_reply": "reply_email",
            "reply": "reply_email",
            "reply_to": "reply_email",
            "reply_to_email": "reply_email",
            "respond": "reply_email",
            "respond_to": "reply_email",
            "compose_response": "reply_email",
            "send_response": "reply_email",
            "send_reply": "reply_email",
            "write_back": "reply_email",
            "answer": "reply_email",
            "answer_email": "reply_email",
            "respond_to_email": "reply_email",
            "respond_email": "reply_email",
            "email_reply": "reply_email",
            "email_respond": "reply_email",
            "resume_conversation": "reply_email",
            "compose": "draft_email",
            "compose_email": "draft_email",
            "write_email": "draft_email",
            "write": "draft_email",
            "create_draft": "draft_email",
            "new_email": "draft_email",
            "create_email": "draft_email",
            "prepare_email": "draft_email",
            "send": "send_email",
            "send_mail": "send_email",
            "send_it": "send_email",
            "dispatch": "send_email",
            "deliver": "send_email",
            "send_draft": "send_email",
            "send_draft_email": "send_email",
            "send_the_email": "send_email",
            "send_the_draft": "send_email",
            "send_composed_email": "send_email",
            "delete": "delete_email",
            "trash": "delete_email",
            "trash_email": "delete_email",
            "remove_email": "delete_email",
            "discard": "delete_email",
            "discard_email": "delete_email",
            "search": "search_emails",
            "search_mail": "search_emails",
            "search_email": "search_emails",
            "find_email": "search_emails",
            "find_emails": "search_emails",
            "find": "search_emails",
            "find_mail": "search_emails",
            "lookup": "search_emails",
            "look_up": "search_emails",
            "query": "search_emails",
            "filter": "search_emails",
            "filter_emails": "search_emails",
            "get_email_by_subject": "search_emails",
            "get_email_by_sender": "search_emails",
            "find_by_subject": "search_emails",
            "find_by_sender": "search_emails",
            "search_by_subject": "search_emails",
            "summarize": "summarize_emails",
            "summary": "summarize_emails",
            "email_summary": "summarize_emails",
            "digest": "summarize_emails",
            "overview": "summarize_emails",
            "brief": "summarize_emails",

            # ── Calendar ──
            "get_events": "list_events",
            "list_event": "list_events",
            "show_events": "list_events",
            "upcoming_events": "list_events",
            "check_calendar": "list_events",
            "show_calendar": "list_events",
            "agenda": "list_events",
            "schedule": "list_events",
            "my_schedule": "list_events",
            "upcoming": "list_events",
            "create": "create_event",
            "add_event": "create_event",
            "new_event": "create_event",
            "schedule_event": "create_event",
            "book": "create_event",
            "book_event": "create_event",
            "add_to_calendar": "create_event",
            "delete_event": "remove_event",
            "cancel_event": "remove_event",
            "remove_event": "remove_event",

            # ── Reminders ──
            "add_reminder": "set_reminder",
            "set": "set_reminder",
            "add": "set_reminder",
            "remind": "set_reminder",
            "remind_me": "set_reminder",
            "create_reminder": "set_reminder",
            "new_reminder": "set_reminder",
            "list_reminders": "list_reminders",
            "show_reminders": "list_reminders",
            "get_reminders": "list_reminders",
            "my_reminders": "list_reminders",
            "list": "list_reminders",
            "show": "list_reminders",
            "delete_reminder": "delete_reminder",
            "remove_reminder": "delete_reminder",
            "cancel_reminder": "delete_reminder",
            "check": "check_due",
            "check_due": "check_due",

            # ── Weather ──
            "get_weather": "current",
            "check_weather": "current",
            "weather": "current",
            "weather_now": "current",
            "current_weather": "current",
            "temperature": "current",
            "whats_the_weather": "current",
            "get_forecast": "forecast",
            "weather_forecast": "forecast",
            "weekly_forecast": "forecast",
            "tomorrow_weather": "forecast",

            # ── Music ──
            "play": "play_music",
            "play_song": "play_music",
            "start_music": "play_music",
            "listen": "play_music",
            "listen_to": "play_music",
            "pause": "pause_music",
            "stop": "pause_music",
            "stop_music": "pause_music",
            "resume": "resume_music",
            "unpause": "resume_music",
            "continue": "resume_music",
            "continue_music": "resume_music",
            "next": "next_track",
            "skip": "next_track",
            "next_song": "next_track",
            "skip_song": "next_track",
            "forward": "next_track",
            "previous": "previous_track",
            "prev": "previous_track",
            "back": "previous_track",
            "previous_song": "previous_track",
            "go_back": "previous_track",
            "current": "current_track",
            "now_playing": "current_track",
            "whats_playing": "current_track",
            "what_is_playing": "current_track",
            "currently_playing": "current_track",
            "find_song": "search_music",
            "find_music": "search_music",
            "volume": "set_volume",
            "set_vol": "set_volume",
            "random": "play_random",
            "surprise": "play_random",
            "random_song": "play_random",
            "surprise_me": "play_random",
            "play_random_song": "play_random",
            # Music — shuffle, repeat, playlists, liked
            "shuffle": "toggle_shuffle",
            "shuffle_on": "toggle_shuffle",
            "shuffle_off": "toggle_shuffle",
            "repeat": "toggle_repeat",
            "repeat_on": "toggle_repeat",
            "repeat_off": "toggle_repeat",
            "loop": "toggle_repeat",
            "my_playlists": "list_playlists",
            "show_playlists": "list_playlists",
            "playlists": "list_playlists",
            "liked_songs": "play_liked",
            "favorites": "play_liked",
            "favourites": "play_liked",
            "liked": "play_liked",
            "add_to": "add_to_playlist",
            "save_song": "add_to_playlist",
            "add_song": "add_to_playlist",
            "play_playlist_by_name": "play_playlist",

            # ── Calculator ──
            "evaluate": "calculate",
            "compute": "calculate",
            "math": "calculate",
            "eval": "calculate",
            "evaluate_expression": "calculate",
            "do_math": "calculate",
            "solve_equation": "solve",

            # ── News ──
            "get_news": "get_headlines",
            "news": "get_headlines",
            "latest_news": "get_headlines",
            "read_news": "get_headlines",
            "top_stories": "get_headlines",
            "top_news": "get_headlines",
            "headlines": "get_headlines",
            "fetch_news": "get_headlines",
            "show_news": "get_headlines",
            "find_news": "search_news",
            "news_about": "search_news",
            "news_search": "search_news",
            "search_articles": "search_news",
            "read_article": "get_article_detail",
            "article_detail": "get_article_detail",
            "full_article": "get_article_detail",
            "open_article": "get_article_detail",
            "show_article": "get_article_detail",

            # ── Maps ──
            "directions": "get_directions",
            "navigate": "get_directions",
            "route": "get_directions",
            "how_to_get": "get_directions",
            "distance": "get_distance",
            "how_far": "get_distance",

            # ── Documents ──
            "create_pdf": "create",
            "make_pdf": "create",
            "generate_pdf": "create",
            "create_document": "create",
            "create_doc": "create",
            "make_document": "create",
            "generate": "create",
            "build": "create",
            "produce": "create",
            # ── Documents (extended) ──
            # ── Documents (all types) ──
            "create_pdf": "create",
            "make_pdf": "create",
            "generate_pdf": "create",
            "create_document": "create",
            "create_doc": "create",
            "make_document": "create",
            "generate": "create",
            "build": "create",
            "produce": "create",
            "create_spreadsheet": "create",
            "make_spreadsheet": "create",
            "generate_spreadsheet": "create",
            "create_excel": "create",
            "make_excel": "create",
            "create_presentation": "create",
            "make_presentation": "create",
            "create_pptx": "create",
            "make_pptx": "create",
            "create_slides": "create",
            "make_slides": "create",

            # ── Contacts ──
            "find_contact": "search_contact",
            "lookup_contact": "search_contact",
            "get_contact": "search_contact",
            "show_contacts": "list_contacts",

            # ── Birthdays ──
            "add_birthday": "add",
            "set_birthday": "add",
            "list_birthdays": "list",
            "show_birthdays": "list",
            "upcoming_birthdays": "list",
            "check_birthdays": "list",
        }

        if action in aliases and aliases[action] in available:
            logger.info(f"Action alias: '{action}' → '{aliases[action]}'")
            return aliases[action]

        # ═══════════════════════════════════════════
        # LEVEL 2: KEYWORD SCORING (catches creative LLM names)
        # All values MUST be lists of strings
        # ═══════════════════════════════════════════
        action_lower = action.lower().replace("-", "_").replace(" ", "_")

        keyword_map = {
            # Gmail
            "read_emails":      ["read", "get", "check", "inbox", "fetch", "show", "view", "mail", "email"],
            "send_email":       ["send", "dispatch", "deliver", "mail_to"],
            "search_emails":    ["search", "find", "lookup", "query", "filter", "by_subject", "by_sender", "locate"],
            "reply_email":      ["reply", "respond", "response", "answer", "write_back", "compose_reply", "compose_response"],
            "draft_email":      ["draft", "compose", "write", "prepare", "new_email", "create_email"],
            "delete_email":     ["delete", "trash", "remove", "discard", "bin"],
            "summarize_emails": ["summarize", "summary", "digest", "overview", "brief"],

            # Calendar
            "list_events":      ["list", "events", "upcoming", "calendar", "agenda", "schedule"],
            "create_event":     ["create", "add", "new", "book", "schedule_event"],
            "remove_event":     ["remove", "delete", "cancel"],

            # Reminders
            "set_reminder":     ["set", "add", "create", "new", "remind"],
            "list_reminders":   ["list", "show", "get", "all", "pending", "view"],
            "delete_reminder":  ["remove", "delete", "cancel", "clear", "done", "complete"],
            "check_due":        ["check", "due", "overdue"],

            # Weather
            "current":          ["current", "now", "today", "weather", "temperature", "check_weather"],
            "forecast":         ["forecast", "week", "tomorrow", "prediction"],

            # Music
            "play_music":       ["play", "start", "song", "listen", "put_on"],
            "pause_music":      ["pause", "stop", "halt", "mute"],
            "resume_music":     ["resume", "unpause", "continue"],
            "next_track":       ["next", "skip", "forward"],
            "previous_track":   ["previous", "prev", "back"],
            "current_track":    ["currently", "playing", "now_playing", "what_song"],
            "search_music":     ["search", "find_song", "look_for"],
            "set_volume":       ["volume", "loud", "quiet", "silent"],
            "toggle_shuffle":   ["shuffle", "randomize", "mix_up"],
            "toggle_repeat":    ["repeat", "loop", "again"],
            "list_playlists":   ["playlists", "my_playlists", "show_playlists"],
            "play_playlist":    ["playlist", "my_playlist", "my_list"],
            "play_liked":       ["liked", "favorites", "favourites", "saved"],
            "play_random":      ["random", "surprise", "anything", "whatever"],
            "add_to_playlist":  ["add_to", "save_to", "add_song"],

            # Calculator
            "calculate":        ["calculate", "compute", "math", "evaluate", "expression", "percent", "sum", "total"],
            "solve":            ["solve", "equation", "variable"],

            # Unit converter
            "convert":          ["convert", "unit", "miles", "km", "celsius", "fahrenheit", "pounds", "kg"],

            # News
            "get_headlines":    ["news", "headlines", "latest", "stories", "top", "fetch_news"],
            "search_news":      ["search_news", "find_news", "about", "specific"],
            "get_article_detail": ["detail", "full", "article", "whole", "entire"],

            # Maps
            "get_directions":   ["directions", "navigate", "route"],
            "get_distance":     ["distance", "far", "miles", "kilometers"],

            # Documents
            "create":           ["create", "make", "generate", "build", "produce"],

            # Contacts
            "add_contact":      ["add", "new_contact", "save_contact"],
            "search_contact":   ["search", "find", "lookup", "locate"],
            "list_contacts":    ["list", "show", "all_contacts"],
        }

        best_match = None
        best_score = 0

        for avail_action in available:
            keywords = keyword_map.get(avail_action, [])

            # Safety: skip if keywords is not a list
            if not isinstance(keywords, list):
                logger.warning(f"keyword_map['{avail_action}'] is not a list, skipping")
                continue

            score = 0

            for keyword in keywords:
                if keyword in action_lower:
                    score += len(keyword)

            # Bonus: available action name in LLM action
            if avail_action.replace("_", "") in action_lower.replace("_", ""):
                score += 10
            # Bonus: LLM action in available action
            if action_lower.replace("_", "") in avail_action.replace("_", ""):
                score += 8

            if score > best_score:
                best_score = score
                best_match = avail_action

        if best_match and best_score >= 3:
            logger.info(f"Action keyword match: '{action}' → '{best_match}' (score={best_score})")
            return best_match

        # ═══════════════════════════════════════════
        # LEVEL 3: FUZZY FALLBACK
        # ═══════════════════════════════════════════

        # Try adding 's'
        if action_lower + "s" in available:
            logger.info(f"Action fuzzy: '{action}' → '{action_lower}s'")
            return action_lower + "s"

        # Try removing 's'
        if action_lower.endswith("s") and action_lower[:-1] in available:
            logger.info(f"Action fuzzy: '{action}' → '{action_lower[:-1]}'")
            return action_lower[:-1]

        # Substring match
        for avail in available:
            if action_lower in avail or avail in action_lower:
                logger.info(f"Action substring: '{action}' → '{avail}'")
                return avail

        # ═══════════════════════════════════════════
        # LEVEL 4: LAST RESORT — pick most relevant default
        # ═══════════════════════════════════════════
        if available:
            # For email-like actions, prefer read_emails
            email_defaults = ["read_emails", "search_emails", "reply_email", "send_email"]
            for ea in email_defaults:
                if ea in available:
                    logger.warning(f"Action last-resort: '{action}' → '{ea}'")
                    return ea
            fallback = available[0]
            logger.warning(f"Action last-resort: '{action}' → '{fallback}'")
            return fallback

        logger.warning(f"No action match for '{action}'. Available: {available}")
        return action

    # ════════════════════════════════════════════════════════
    # TOOL INVOCATION
    # ════════════════════════════════════════════════════════

    async def _invoke_tool(
        self, tool: Any, action: str, params: Dict[str, Any]
    ) -> Any:
        """
        Invoke a tool's action method.
        Handles both sync and async tool methods.
        """
        # ─── RESOLVE ACTION NAME (fuzzy matching) ───
        resolved_action = self._resolve_action(tool, action)

        if resolved_action != action:
            logger.debug(f"Resolved action {action!r} to {resolved_action!r}")

        # Get the action method from the tool
        method = getattr(tool, resolved_action, None)

        if method is None:
            # Try generic execute method
            method = getattr(tool, "execute", None)
            if method:
                params["action"] = resolved_action
            else:
                raise AttributeError(
                    f"Tool '{tool.__class__.__name__}' has no method '{resolved_action}'"
                )

        # Call the method
        if asyncio.iscoroutinefunction(method):
            return await method(**params)
        else:
            # Run sync method in executor to avoid blocking
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, lambda: method(**params))

    async def _confirm(self, message: str) -> bool:
        """Ask for confirmation via the registered callback."""
        if self._confirmation_callback:
            try:
                if asyncio.iscoroutinefunction(self._confirmation_callback):
                    return await self._confirmation_callback(message)
                else:
                    return self._confirmation_callback(message)
            except Exception as e:
                logger.error(f"Confirmation callback error: {e}")
                return False

        # Default: auto-confirm (for testing)
        logger.warning(
            f"No confirmation callback set. Auto-confirming: {message}"
        )
        return True

    def execute_plan_sync(self, plan: ExecutionPlan) -> Dict[str, Any]:
        """Synchronous wrapper for execute_plan."""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(
                        asyncio.run, self.execute_plan(plan)
                    )
                    return future.result()
            else:
                return loop.run_until_complete(self.execute_plan(plan))
        except RuntimeError:
            return asyncio.run(self.execute_plan(plan))