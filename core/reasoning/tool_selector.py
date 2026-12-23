"""
BRUNO — Tool Selector
Determines which tools to invoke and with what parameters.
Works with the tool registry to match intent → tool.
"""

import json
import re
from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger

logger = get_logger("reasoning.tool_selector")


TOOL_SELECTION_PROMPT = """You are a tool selection engine. Given a user request and available tools,
determine which tool(s) to call and with what parameters.

CRITICAL RULES:
1. You MUST ONLY use tool names and action names from the EXACT list below.
2. Do NOT invent actions that are not listed.
3. Select the MINIMUM number of tools needed (usually just 1).
4. If no tool is needed (general chat), return empty tools list.
5. Mark destructive actions (send, delete) as needing confirmation.

AVAILABLE TOOLS AND EXACT ACTIONS:
{tool_actions}

Respond in this exact JSON format:
{{
    "needs_tool": true,
    "tool_calls": [
        {{
            "tool": "exact_tool_name",
            "action": "exact_action_name",
            "params": {{}},
            "needs_confirmation": false,
            "reason": "why this tool"
        }}
    ]
}}"""


class ToolSelector:
    """
    Selects appropriate tools for a given user request.
    
    Uses a combination of:
    1. Keyword-based heuristics (fast path)
    2. LLM-based selection (accurate path)
    """

    def __init__(self, model_manager, tool_registry=None):
        self.llm = model_manager
        self.tool_registry = tool_registry
        logger.info("ToolSelector initialized")

    def _get_tool_actions_string(self) -> str:
        """Build a string listing all tools and their exact actions."""
        if self.tool_registry:
            try:
                lines = []
                for tool_name in self.tool_registry.list_tools():
                    tool = self.tool_registry.get_tool(tool_name)
                    if tool and hasattr(tool, 'actions'):
                        actions = list(tool.actions.keys())
                        actions_str = ", ".join(actions)
                        desc = getattr(tool, 'description', '')
                        lines.append(f"  - {tool_name} ({desc}): [{actions_str}]")
                return "\n".join(lines)
            except Exception:
                pass

        # Fallback
        return """  - gmail: [read_emails, send_email, search_emails, reply_email, draft_email, delete_email, summarize_emails]
  - calendar: [list_events, create_event, remove_event]
  - reminder: [add, list, remove]
  - weather: [current, forecast]
  - news: [get_headlines, search_news, get_article_detail]
  - calculator: [calculate, solve]
  - unit_converter: [convert]
  - music: [play_music, pause_music, resume_music, next_track, previous_track, current_track, search_music, set_volume, toggle_shuffle, toggle_repeat, list_playlists, play_playlist, play_liked, add_to_playlist, play_random]
  - quotes: [joke, fun_fact, motivation, quote]
  - maps: [get_directions, get_distance]
  - code_helper: [write_code, explain_code, debug_code]
  - contacts: [add_contact, search_contact, list_contacts]
  - birthday: [add, list]"""

    def get_available_tools(self) -> List[Dict[str, str]]:
        """Get list of available tools with descriptions."""
        if self.tool_registry:
            return self.tool_registry.get_tool_descriptions()

        tools_config = settings.tools_config.enabled_tools
        return [
            {"name": name, "enabled": enabled}
            for name, enabled in tools_config.items()
            if enabled
        ]

    def select_tools(
        self,
        user_input: str,
        intent: Optional[str] = None,
        context: str = "",
    ) -> Dict[str, Any]:
        """Select tools for a user request."""
        # ─── FAST PATH: Intent-based selection ───
        if intent:
            fast_result = self._intent_to_tools(intent, user_input)
            if fast_result:
                logger.debug(f"Fast tool selection for intent '{intent}': {fast_result}")
                return fast_result

        # ─── ACCURATE PATH: LLM-based selection ───
        return self._llm_select(user_input, context)

    def _intent_to_tools(
        self, intent: str, user_input: str
    ) -> Optional[Dict[str, Any]]:
        """Map intent directly to tool calls (fast path)."""
        input_lower = user_input.lower()

        # ─── No-tool intents ───
        no_tool_intents = ["conversation", "greeting"]
        if intent in no_tool_intents:
            return {"needs_tool": False, "tool_calls": []}

        # ─── MUSIC: Special handling (needs custom param extraction) ───
        if intent == "music":
            if not settings.is_tool_enabled("music"):
                logger.warning("Tool 'music' is disabled")
                return None

            music_action = self._classify_music_action(input_lower)
            music_params = self._extract_music_params(input_lower, music_action)

            logger.info(f"Music action: '{music_action}', params: {music_params}")

            return {
                "needs_tool": True,
                "tool_calls": [
                    {
                        "tool": "music",
                        "action": music_action,
                        "params": music_params,
                        "needs_confirmation": False,
                        "reason": f"Intent: music, action: {music_action}",
                    }
                ],
            }

        # ─── All other intents ───
        intent_map = {
            "weather": {
                "tool": "weather",
                "action": "current",
                "params": self._extract_weather_params(input_lower),
                "needs_confirmation": False,
            },
            "email": {
                "tool": "gmail",
                "action": self._classify_email_action(input_lower),
                "params": self._extract_email_params(input_lower),
                "needs_confirmation": any(w in input_lower for w in [
                    "send", "reply", "respond", "delete", "trash"
                ]),
            },
            "travel": {
                "tool": self._classify_travel_tool(input_lower),
                "action": self._classify_travel_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "calendar": {
                "tool": "calendar",
                "action": self._classify_calendar_action(input_lower),
                "params": self._extract_calendar_params(input_lower),
                "needs_confirmation": any(w in input_lower for w in [
                    "add", "create", "delete", "cancel", "remove"
                ]),
            },
            "reminder": {
                "tool": "reminder",
                "action": self._classify_reminder_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "news": {
                "tool": "news",
                "action": "get_headlines",
                "params": {},
                "needs_confirmation": False,
            },
            "calculate": {
                "tool": "calculator",
                "action": "calculate",
                "params": {"expression": user_input},
                "needs_confirmation": False,
            },
            "fun": {
                "tool": "quotes",
                "action": self._classify_fun_action(input_lower),
                "params": {},
                "needs_confirmation": False,
            },
            "code": {
                "tool": "code_helper",
                "action": self._classify_code_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "recipe": {
                "tool": "recipe",
                "action": self._classify_recipe_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "document": {
                "tool": self._classify_document_tool(input_lower),
                "action": "create",
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "birthday": {
                "tool": "birthday",
                "action": self._classify_birthday_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "entertainment": {
                "tool": "entertainment",
                "action": self._classify_entertainment_action(input_lower),
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
            "maps": {
                "tool": "maps",
                "action": "get_directions",
                "params": {"query": user_input},
                "needs_confirmation": False,
            },
        }

        if intent in intent_map:
            tool_info = intent_map[intent]

            if not settings.is_tool_enabled(tool_info["tool"]):
                logger.warning(f"Tool '{tool_info['tool']}' is disabled")
                return None

            return {
                "needs_tool": True,
                "tool_calls": [
                    {
                        "tool": tool_info["tool"],
                        "action": tool_info["action"],
                        "params": tool_info["params"],
                        "needs_confirmation": tool_info["needs_confirmation"],
                        "reason": f"Intent: {intent}",
                    }
                ],
            }

        return None

    def _llm_select(
        self, user_input: str, context: str = ""
    ) -> Dict[str, Any]:
        """Use LLM for accurate tool selection (slow path)."""
        tool_actions_str = self._get_tool_actions_string()

        prompt = (
            f"Context: {context}\n\n"
            f"User request: \"{user_input}\"\n\n"
            f"Select the tool(s) to use. ONLY use tools and actions from the list above. "
            f"If no tool needed, set needs_tool to false. Use MINIMUM steps (usually 1)."
        )

        system_prompt = TOOL_SELECTION_PROMPT.format(tool_actions=tool_actions_str)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        try:
            result = self.llm.chat(
                messages=messages,
                temperature=0.2,
                max_tokens=512,
            )

            parsed = self._parse_tool_selection(result["content"])
            if parsed:
                return parsed

        except Exception as e:
            logger.error(f"LLM tool selection error: {e}")

        return {"needs_tool": False, "tool_calls": []}

    def _parse_tool_selection(self, content: str) -> Optional[Dict[str, Any]]:
        """Parse tool selection JSON from LLM response."""
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(content[start:end])
            except json.JSONDecodeError:
                pass

        return None

    # ════════════════════════════════════════════════════════
    # PARAMETER EXTRACTION HELPERS
    # ════════════════════════════════════════════════════════

    def _extract_weather_params(self, text: str) -> Dict[str, Any]:
        """Extract city/location from weather request."""
        params = {"query": text}
        text = text.strip().rstrip("?!.")

        # "weather in/for/at X"
        for prep in ["in ", "for ", "at ", "of "]:
            pattern = f"weather {prep}"
            if pattern in text:
                city = text.split(pattern, 1)[1].strip()
                if city:
                    params["city"] = city
                    return params

        # "X weather"
        if text.endswith("weather"):
            before = text.replace("weather", "").strip()
            for prefix in ["whats the", "what's the", "what is the",
                          "how is the", "hows the", "how's the",
                          "check", "get", "show", "current",
                          "tell me", "give me"]:
                before = before.replace(prefix, "").strip()
            if before and len(before) > 1:
                params["city"] = before
                return params

        # "weather X"
        if "weather" in text:
            after = text.split("weather", 1)[1].strip()
            for suffix in ["today", "now", "currently", "right now",
                          "please", "pls"]:
                after = after.replace(suffix, "").strip()
            if after and len(after) > 1:
                params["city"] = after
                return params

        return params

    def _classify_email_action(self, text: str) -> str:
        """Classify email action type."""
        if any(w in text for w in ["reply", "respond", "write back", "answer"]):
            return "reply_email"
        if any(w in text for w in ["send", "email to", "mail to"]):
            return "send_email"
        if any(w in text for w in ["search", "find"]):
            return "search_emails"
        if any(w in text for w in ["delete", "remove", "trash"]):
            return "delete_email"
        if any(w in text for w in ["draft", "compose", "write"]):
            return "draft_email"
        if any(w in text for w in ["summarize", "summary"]):
            return "summarize_emails"
        return "read_emails"

    def _extract_email_params(self, text: str) -> Dict[str, Any]:
        """Extract email parameters."""
        return {"query": text}

    def _classify_calendar_action(self, text: str) -> str:
        """Classify calendar action type."""
        if any(w in text for w in ["add", "create", "schedule", "book", "block", "new"]):
            return "create_event"
        if any(w in text for w in ["delete", "remove", "cancel"]):
            return "remove_event"
        return "list_events"

    def _extract_calendar_params(self, text: str) -> Dict[str, Any]:
        """Extract calendar parameters."""
        return {"query": text}

    def _classify_reminder_action(self, text: str) -> str:
        """Classify reminder action."""
        if any(w in text for w in ["list", "show", "what", "all", "pending"]):
            return "list"
        if any(w in text for w in ["delete", "remove", "cancel", "done", "complete"]):
            return "remove"
        return "add"

    def _classify_music_action(self, text: str) -> str:
        """Classify music action from user input text."""

        # ── Playback controls (check FIRST — most specific) ──
        if any(w in text for w in ["stop", "pause"]):
            return "pause_music"
        if any(w in text for w in ["resume", "continue", "unpause"]):
            return "resume_music"
        if any(w in text for w in ["skip", "next"]):
            return "next_track"
        if any(w in text for w in ["previous", "back", "prev"]):
            return "previous_track"
        if any(w in text for w in [
            "what's playing", "whats playing", "currently playing",
            "now playing", "what is playing", "current song",
        ]):
            return "current_track"
        if "volume" in text:
            return "set_volume"

        # ── Shuffle / Repeat ──
        if "shuffle" in text:
            return "toggle_shuffle"
        if any(w in text for w in ["repeat", "loop"]):
            return "toggle_repeat"

        # ── List playlists (just show, NOT play) ──
        if any(phrase in text for phrase in [
            "show my playlists", "list my playlists", "my playlists",
            "show playlists", "list playlists", "all playlists",
            "what playlists",
        ]):
            return "list_playlists"

        # ── Play specific playlist (check BEFORE generic play) ──
        if any(phrase in text for phrase in [
            "my playlist", "playlist", "my list",
        ]):
            return "play_playlist"

        # ── Liked / favorites ──
        if any(w in text for w in [
            "liked songs", "liked", "favorites", "favourites",
            "saved songs", "my songs", "my music",
        ]):
            return "play_liked"

        # ── Random / surprise ──
        if any(w in text for w in [
            "random", "surprise", "anything", "whatever",
            "something", "any song",
        ]):
            return "play_random"

        # ── Add to playlist ──
        if any(phrase in text for phrase in [
            "add to playlist", "save to playlist", "add this to",
            "add song to", "save song",
        ]):
            return "add_to_playlist"

        # ── Search only (don't play) ──
        if any(phrase in text for phrase in [
            "search for", "find song", "look for", "search music",
            "find me a song",
        ]):
            return "search_music"

        # ── Default: play music ──
        return "play_music"

    def _extract_music_params(self, text: str, action: str) -> Dict[str, Any]:
        """Extract clean parameters for music actions."""

        # Actions that need no params
        if action in [
            "pause_music", "resume_music", "next_track",
            "previous_track", "current_track", "play_liked",
            "play_random", "list_playlists",
        ]:
            return {}

        # Volume — extract number
        if action == "set_volume":
            match = re.search(r'(\d+)', text)
            vol = int(match.group(1)) if match else 50
            return {"volume": vol, "query": text}

        # Shuffle / Repeat — pass text so the tool can parse on/off
        if action in ["toggle_shuffle", "toggle_repeat"]:
            return {"query": text}

        # Add to playlist — extract playlist name
        if action == "add_to_playlist":
            clean = text
            for prefix in [
                "add to playlist ", "save to playlist ", "add this to ",
                "add song to ", "save song to ",
            ]:
                if clean.startswith(prefix):
                    clean = clean[len(prefix):].strip()
                    break
            return {"playlist_name": clean, "query": text}

        # Play playlist — extract playlist name
        if action == "play_playlist":
            clean = text
            for prefix in [
                "play my playlist ", "play playlist ", "play my list ",
                "play the playlist ", "put on my playlist ",
                "start my playlist ", "open my playlist ",
                "play list ", "put on playlist ",
            ]:
                if clean.startswith(prefix):
                    clean = clean[len(prefix):].strip()
                    break
            # Also remove trailing filler
            for suffix in [" please", " pls", " thanks", " now"]:
                if clean.endswith(suffix):
                    clean = clean[:-len(suffix)].strip()
            return {"name": clean, "query": clean}

        # Play music / search — extract the actual query
        if action in ["play_music", "search_music"]:
            clean = text
            for prefix in [
                "play songs by ", "play music by ", "play artist ",
                "play album ", "play the album ", "play song ",
                "play the song ", "listen to ", "put on ",
                "start playing ", "play me ", "play some ",
                "play ", "search for ", "find ", "look for ",
            ]:
                if clean.startswith(prefix):
                    clean = clean[len(prefix):].strip()
                    break
            # Remove trailing filler
            for suffix in [" please", " pls", " thanks", " now",
                          " on spotify", " for me"]:
                if clean.endswith(suffix):
                    clean = clean[:-len(suffix)].strip()
            return {"query": clean}

        # Fallback
        return {"query": text}

    def _classify_fun_action(self, text: str) -> str:
        """Classify fun/entertainment action."""
        if "joke" in text:
            return "joke"
        if "fact" in text:
            return "fun_fact"
        if any(w in text for w in ["motivat", "inspir"]):
            return "motivation"
        return "quote"
    
    def _classify_code_action(self, text: str) -> str:
        """Classify code helper action."""
        if any(w in text for w in ["explain", "what does", "how does"]):
            return "explain_code"
        if any(w in text for w in ["debug", "fix", "bug", "error", "broken"]):
            return "debug_code"
        if any(w in text for w in ["review", "check my", "look at my"]):
            return "review_code"
        if any(w in text for w in ["optimize", "faster", "improve performance"]):
            return "optimize_code"
        if any(w in text for w in ["convert", "translate", "port"]):
            return "convert_code"
        if any(w in text for w in ["regex", "regular expression", "pattern"]):
            return "write_regex"
        if any(w in text for w in ["sql", "query", "database"]):
            return "write_sql"
        if any(w in text for w in ["test", "unit test", "pytest"]):
            return "write_test"
        if any(w in text for w in ["error message", "traceback", "exception"]):
            return "explain_error"
        return "write_code"

    def _classify_recipe_action(self, text: str) -> str:
        """Classify recipe action."""
        if any(w in text for w in ["i have", "ingredients", "with", "using"]):
            return "suggest_by_ingredients"
        if any(w in text for w in ["meal plan", "plan my meals", "weekly plan", "daily plan"]):
            return "meal_plan"
        if any(w in text for w in ["quick", "fast", "easy", "simple", "under 30", "15 minute"]):
            return "quick_recipe"
        if any(w in text for w in ["healthy", "nutritious", "diet", "low calorie", "clean eating"]):
            return "healthy_recipe"
        if any(w in text for w in ["indian", "italian", "chinese", "mexican", "thai", "japanese", "korean", "french", "cuisine"]):
            return "cuisine_recipe"
        if any(w in text for w in ["tip", "technique", "how to", "trick"]):
            return "cooking_tip"
        if any(w in text for w in ["substitute", "instead of", "replacement", "alternative"]):
            return "substitute"
        if any(w in text for w in ["nutrition", "calories", "protein", "carbs", "fat"]):
            return "nutrition_info"
        return "find_recipe"

    def _classify_entertainment_action(self, text: str) -> str:
        """Classify entertainment action."""
        if any(w in text for w in ["movie", "film", "watch"]):
            return "recommend_movie"
        if any(w in text for w in ["book", "read", "novel"]):
            return "recommend_book"
        if any(w in text for w in ["show", "series", "tv", "binge"]):
            return "recommend_show"
        if any(w in text for w in ["anime", "manga"]):
            return "recommend_anime"
        if any(w in text for w in ["game", "gaming", "play"]):
            return "recommend_game"
        if any(w in text for w in ["podcast"]):
            return "recommend_podcast"
        if any(w in text for w in ["mood", "feeling", "happy", "sad", "bored"]):
            return "recommend_by_mood"
        if any(w in text for w in ["similar", "like", "same as", "enjoyed", "loved"]):
            return "recommend_similar"
        if any(w in text for w in ["trending", "popular", "hot", "new"]):
            return "whats_trending"
        if any(w in text for w in ["review", "opinion", "thoughts on", "is it good"]):
            return "review"
        return "recommend"
    
    def _classify_document_tool(self, text: str) -> str:
        """Determine which document tool to use."""
        if any(w in text for w in ["excel", "xlsx", "spreadsheet", "sheet"]):
            return "excel"
        if any(w in text for w in ["powerpoint", "pptx", "presentation", "ppt", "slides"]):
            return "pptx"
        if any(w in text for w in ["word", "docx", "doc "]):
            return "word"
        if any(w in text for w in ["pdf"]):
            return "pdf"
        return "pdf"

    def _classify_birthday_action(self, text: str) -> str:
        """Classify birthday action."""
        if any(w in text for w in ["add", "save", "set", "store", "new"]):
            return "add"
        if any(w in text for w in ["list", "show", "all", "saved"]):
            return "list"
        if any(w in text for w in ["today", "check"]):
            return "check_today"
        if any(w in text for w in ["upcoming", "next", "soon", "coming"]):
            return "upcoming"
        if any(w in text for w in ["remove", "delete"]):
            return "remove"
        if any(w in text for w in ["wish", "message", "greet"]):
            return "generate_wish"
        return "list"
    
    def _classify_maps_action(self, text: str) -> str:
        """Classify maps/travel action."""
        if any(w in text for w in ["distance", "how far", "km", "miles"]):
            return "get_distance"
        if any(w in text for w in ["nearby", "near me", "closest", "find a", "where is"]):
            return "find_nearby"
        if any(w in text for w in ["traffic", "rush hour", "congestion"]):
            return "estimate_traffic"
        return "get_directions"
    
    def _classify_travel_tool(self, text: str) -> str:
        """Determine which travel tool to use."""
        if any(w in text for w in ["flight", "fly", "airline", "airport", "plane"]):
            return "flight"
        if any(w in text for w in ["hotel", "stay", "accommodation", "resort", "hostel", "lodge"]):
            return "hotel"
        if any(w in text for w in [
            "itinerary", "trip plan", "travel plan", "day plan",
            "plan a trip", "plan trip", "plan my trip",
            "what to do in", "things to do",
        ]):
            return "itinerary"
        # Default for generic "travel" intent
        return "itinerary"

    def _classify_travel_action(self, text: str) -> str:
        """Determine travel action."""
        # Flight actions
        if any(w in text for w in ["track", "status", "where is", "locate"]):
            return "track_flight"
        if any(w in text for w in ["search flight", "find flight", "flights from", "flights between"]):
            return "search_flights"
        # Hotel actions
        if any(w in text for w in ["compare", "comparison", "vs", "versus"]):
            return "compare_hotels"
        if any(w in text for w in ["hotel", "stay", "accommodation"]):
            return "search_hotels"
        # Itinerary actions
        if any(w in text for w in ["quick", "overview", "guide", "highlights"]):
            return "quick_plan"
        return "create_itinerary"