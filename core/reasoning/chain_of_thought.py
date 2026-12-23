"""
BRUNO — Chain of Thought Reasoning
Forces the LLM to think step-by-step before acting.
Produces structured reasoning traces for complex tasks.
"""

import json
from typing import Optional, List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("reasoning.cot")


COT_SYSTEM_PROMPT = """You are Bruno's reasoning engine. For every user request,
think through it step by step before deciding what to do.

CRITICAL RULES:
1. You MUST ONLY use tool names and action names from the EXACT list provided.
2. Do NOT invent tool names or action names that are not in the list.
3. Use the MINIMUM number of steps possible.
4. For simple requests, use ONE step only.

AVAILABLE TOOLS AND THEIR EXACT ACTIONS:
{tool_actions}

For EACH request, produce a structured analysis in this EXACT JSON format:
{{
    "understanding": "what the user wants",
    "complexity": "simple|moderate|complex",
    "needs_clarification": false,
    "clarification_question": null,
    "reasoning_steps": [
        "Step 1: ..."
    ],
    "tools_needed": ["tool_name"],
    "execution_plan": [
        {{
            "step": 1,
            "tool": "exact_tool_name",
            "action": "exact_action_name",
            "params": {{}},
            "depends_on": null,
            "needs_confirmation": false
        }}
    ],
    "response_template": "What to say to the user",
    "confidence": 0.9
}}

IMPORTANT EXAMPLES:
- "reply to the RS Gaming email" → ONE step: gmail.reply_email
- "read my mail" → ONE step: gmail.read_emails
- "send email to X" → ONE step: gmail.send_email
- "what's the weather" → ONE step: weather.current or weather.get_weather
- Do NOT add extra steps like "check_recipient_info" or "verify_email" — these don't exist."""


# Default tool actions (used when registry not available)
DEFAULT_TOOL_ACTIONS = {
    "gmail": ["read_emails", "send_email", "search_emails", "reply_email", "draft_email", "delete_email", "summarize_emails"],
    "calendar": ["list_events", "create_event", "remove_event"],
    "reminder": ["add", "list", "remove"],
    "weather": ["current", "forecast", "get_weather"],
    "news": ["get_headlines", "search_news", "get_article_detail"],
    "calculator": ["calculate", "solve"],
    "unit_converter": ["convert"],
    "music": ["play_music", "pause_music", "resume_music", "next_track", "previous_track", "current_track", "search_music", "set_volume"],
    "quotes": ["joke", "fun_fact", "motivation", "quote", "get_quote"],
    "maps": ["get_directions", "get_distance"],
    "contacts": ["add", "search", "list"],
    "birthday": ["add", "list"],
    "code_helper": ["write_code", "explain_code", "debug_code"],
    "recipe": ["suggest", "search"],
    "entertainment": ["recommend_movie", "recommend_book"],
    "pdf": ["create"],
    "word": ["create"],
    "excel": ["create"],
    "powerpoint": ["create"],
    "whatsapp": ["send_message"],
    "flight": ["search"],
    "hotel": ["search"],
    "itinerary": ["plan"],
}


class ChainOfThought:
    """
    Chain-of-Thought reasoning engine.
    
    Forces structured thinking before any action is taken.
    Catches ambiguity, plans multi-step executions, and
    identifies risks before they happen.
    """

    def __init__(self, model_manager):
        self.llm = model_manager
        self._tool_registry = None
        logger.info("ChainOfThought reasoning engine initialized")

    def set_tool_registry(self, registry):
        """Set tool registry for accurate action lists."""
        self._tool_registry = registry

    def _get_tool_actions_string(self) -> str:
        """Build a string listing all tools and their exact actions."""
        tool_actions = {}

        # Try to get from registry (most accurate)
        if self._tool_registry:
            try:
                for tool_name in self._tool_registry.list_tools():
                    tool = self._tool_registry.get_tool(tool_name)
                    if tool and hasattr(tool, 'actions'):
                        tool_actions[tool_name] = list(tool.actions.keys())
                    else:
                        tool_actions[tool_name] = ["execute"]
            except Exception:
                tool_actions = DEFAULT_TOOL_ACTIONS
        else:
            tool_actions = DEFAULT_TOOL_ACTIONS

        # Format as readable string
        lines = []
        for tool, actions in tool_actions.items():
            actions_str = ", ".join(actions)
            lines.append(f"  - {tool}: [{actions_str}]")
        return "\n".join(lines)

    def reason(
        self,
        user_input: str,
        available_tools: List[str],
        conversation_history: Optional[List[Dict[str, str]]] = None,
        user_profile: str = "",
        relevant_memories: str = "",
    ) -> Dict[str, Any]:
        """
        Apply chain-of-thought reasoning to a user request.
        """
        # Build context
        context_parts = []
        
        if conversation_history:
            recent = conversation_history[-6:]
            history_str = "\n".join(
                f"{m['role'].upper()}: {m['content']}" for m in recent
            )
            context_parts.append(f"Recent conversation:\n{history_str}")

        if user_profile:
            context_parts.append(f"User profile:\n{user_profile}")

        if relevant_memories:
            context_parts.append(f"Relevant context:\n{relevant_memories}")

        context = "\n\n".join(context_parts) if context_parts else "No additional context."

        # Build tool actions list
        tool_actions_str = self._get_tool_actions_string()

        # Build system prompt with actual tool actions
        system_prompt = COT_SYSTEM_PROMPT.format(tool_actions=tool_actions_str)

        prompt = (
            f"Context:\n{context}\n\n"
            f"User request: \"{user_input}\"\n\n"
            f"REMEMBER: Only use action names from the EXACT list above. "
            f"Use minimum steps. Think step by step and produce JSON."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]

        try:
            result = self.llm.chat(
                messages=messages,
                temperature=0.3,
                max_tokens=1024,
            )

            content = result["content"]
            parsed = self._parse_reasoning(content)

            if parsed:
                # Validate action names against known tools
                parsed = self._validate_actions(parsed)

                logger.info(
                    f"Reasoning complete: complexity={parsed.get('complexity', '?')}, "
                    f"tools={parsed.get('tools_needed', [])}, "
                    f"confidence={parsed.get('confidence', '?')}"
                )
                return parsed
            else:
                logger.warning("Failed to parse reasoning, using simple fallback")
                return self._simple_fallback(user_input, available_tools)

        except Exception as e:
            logger.error(f"Reasoning error: {e}")
            return self._simple_fallback(user_input, available_tools)

    def _validate_actions(self, parsed: Dict[str, Any]) -> Dict[str, Any]:
        """
        Validate and fix action names in the parsed reasoning.
        If the LLM still invented an action, try to map it to the closest real one.
        """
        tool_actions = DEFAULT_TOOL_ACTIONS
        if self._tool_registry:
            try:
                for tool_name in self._tool_registry.list_tools():
                    tool = self._tool_registry.get_tool(tool_name)
                    if tool and hasattr(tool, 'actions'):
                        tool_actions[tool_name] = list(tool.actions.keys())
            except Exception:
                pass

        execution_plan = parsed.get("execution_plan", [])
        for step in execution_plan:
            tool_name = step.get("tool", "")
            action = step.get("action", "")

            if tool_name in tool_actions:
                valid_actions = tool_actions[tool_name]
                if action not in valid_actions:
                    # Try to find closest match
                    best = self._find_closest_action(action, valid_actions)
                    if best:
                        logger.info(f"Validated action: '{action}' → '{best}' for {tool_name}")
                        step["action"] = best

        return parsed

    def _find_closest_action(self, action: str, valid_actions: List[str]) -> Optional[str]:
        """Find the closest valid action name."""
        action_lower = action.lower().replace("-", "_").replace(" ", "_")

        # Direct match
        for va in valid_actions:
            if va == action_lower:
                return va

        # Keyword matching
        keyword_scores = {}
        for va in valid_actions:
            score = 0
            va_parts = va.lower().split("_")
            action_parts = action_lower.split("_")

            for part in action_parts:
                if part in va.lower():
                    score += len(part)
                for vp in va_parts:
                    if part == vp:
                        score += 5
                    elif part in vp or vp in part:
                        score += 2

            keyword_scores[va] = score

        if keyword_scores:
            best = max(keyword_scores, key=keyword_scores.get)
            if keyword_scores[best] >= 3:
                return best

        # Default: first action
        return valid_actions[0] if valid_actions else None

    def _parse_reasoning(self, content: str) -> Optional[Dict[str, Any]]:
        """Parse the JSON reasoning output from the LLM."""
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

        if "```json" in content:
            try:
                json_str = content.split("```json")[1].split("```")[0].strip()
                return json.loads(json_str)
            except (IndexError, json.JSONDecodeError):
                pass

        if "```" in content:
            try:
                json_str = content.split("```")[1].split("```")[0].strip()
                return json.loads(json_str)
            except (IndexError, json.JSONDecodeError):
                pass

        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(content[start:end])
            except json.JSONDecodeError:
                pass

        return None
    
    def _extract_city(self, text: str) -> str:
        """Extract city name from weather-related text."""
        text = text.strip().rstrip("?!.")

        # Pattern: "weather in X" / "weather for X" / "weather at X"
        for prep in ["in ", "for ", "at ", "of "]:
            pattern = f"weather {prep}"
            if pattern in text:
                return text.split(pattern, 1)[1].strip()

        # Pattern: "X weather"
        if text.endswith("weather"):
            before = text.replace("weather", "").strip()
            # Remove common prefixes
            for prefix in ["whats the", "what's the", "what is the",
                          "how is the", "hows the", "how's the",
                          "check", "get", "show", "current",
                          "tell me", "give me"]:
                before = before.replace(prefix, "").strip()
            if before and len(before) > 1:
                return before

        # Pattern: "weather X" (at the end)
        if "weather" in text:
            after = text.split("weather", 1)[1].strip()
            # Remove common suffixes
            for suffix in ["today", "now", "currently", "right now",
                          "please", "pls"]:
                after = after.replace(suffix, "").strip()
            if after and len(after) > 1:
                return after

        # Pattern: standalone follow-up like "yes goa" or "goa"
        # (handled by follow-up detection, not here)

        return ""

    def _simple_fallback(
        self, user_input: str, available_tools: List[str]
    ) -> Dict[str, Any]:
        """Simple fallback when full reasoning fails."""
        return {
            "understanding": user_input,
            "complexity": "simple",
            "needs_clarification": False,
            "clarification_question": None,
            "reasoning_steps": ["Respond directly to the user"],
            "tools_needed": [],
            "execution_plan": [],
            "response_template": None,
            "confidence": 0.5,
        }

    def quick_reason(
        self, user_input: str, available_tools: List[str]
    ) -> Optional[Dict[str, Any]]:
        """
        Lightweight reasoning for simple requests.
        Skips full CoT for speed, uses heuristics.
        Returns None if request needs full reasoning.
        """
        input_lower = user_input.lower().strip()

        # ─── GREETINGS & ACKNOWLEDGMENTS — no tool needed ───
        greeting_words = [
            "hello", "hi ", "hey ", "good morning", "good evening",
            "how are you", "what's up", "sup", "howdy",
        ]
        acknowledgment_words = [
            "ok", "okay", "cool", "nice", "great", "thanks",
            "thank you", "good", "awesome", "perfect", "got it",
            "sure", "alright", "yep", "yup", "yupp", "yeah",
            "good one", "haha", "lol", "wow", "interesting",
            "noted", "sweet", "brilliant", "fair enough",
        ]
        
        is_greeting = any(w in input_lower for w in greeting_words)
        is_acknowledgment = any(input_lower.strip().startswith(w) or input_lower.strip() == w 
                               for w in acknowledgment_words)
        
        if (is_greeting or is_acknowledgment) and len(input_lower.split()) < 8:
            return {
                "understanding": "greeting/acknowledgment",
                "complexity": "simple",
                "needs_clarification": False,
                "clarification_question": None,
                "reasoning_steps": ["Respond naturally"],
                "tools_needed": [],
                "execution_plan": [],
                "response_template": None,
                "confidence": 0.95,
            }
        # ─── WEATHER ───
        if any(w in input_lower for w in ["weather", "temperature", "forecast", "rain", "sunny"]):
            action = "get_forecast" if "forecast" in input_lower else "get_weather"
            # Extract city directly
            city = self._extract_city_from_text(input_lower)
            params = {"query": user_input}
            if city:
                params["city"] = city
            plan = self._quick_plan("weather", action, user_input)
            plan["execution_plan"][0]["params"] = params
            return plan

        # ─── READ EMAIL ───
        if any(w in input_lower for w in ["read mail", "read email", "check mail",
                "check email", "inbox", "my mail", "my email", "any email",
                "any mail", "new mail", "new email", "unread"]):
            return self._quick_plan("gmail", "read_emails", user_input)

        # ─── REPLY EMAIL (FOLLOW-UP) ───
        if any(w in input_lower for w in ["reply", "respond to", "reply to",
                "respond", "write back"]) and any(
                w in input_lower for w in ["mail", "email", "it", "that",
                "them", "him", "her", "the"]):
            return self._quick_plan("gmail", "reply_email", user_input,
                                     needs_confirmation=True)

        # ─── SEND EMAIL ───
        if any(w in input_lower for w in ["send email", "send mail",
                "send a mail", "send a email", "send an email",
                "email to", "mail to"]):
            return self._quick_plan("gmail", "send_email", user_input,
                                     needs_confirmation=True)

        # ─── DRAFT EMAIL ───
        if any(w in input_lower for w in ["draft", "compose", "write email",
                "write mail", "write a mail", "write a email"]):
            return self._quick_plan("gmail", "draft_email", user_input)

        # ─── SEARCH EMAIL ───
        if any(w in input_lower for w in ["search email", "search mail",
                "find email", "find mail"]):
            return self._quick_plan("gmail", "search_emails", user_input)

        # ─── DELETE EMAIL ───
        if any(w in input_lower for w in ["delete email", "delete mail",
                "trash email", "trash mail", "remove email"]):
            return self._quick_plan("gmail", "delete_email", user_input,
                                     needs_confirmation=True)

        # ─── SUMMARIZE EMAIL ───
        if any(w in input_lower for w in ["summarize email", "summarize mail",
                "email summary", "mail summary"]):
            return self._quick_plan("gmail", "summarize_emails", user_input)

        # ─── SEND (follow-up, e.g., "ok send", "send it") ───
        if input_lower in ["send", "send it", "ok send", "yes send",
                           "send now", "go ahead and send", "just send",
                           "send the email", "send the mail"]:
            return self._quick_plan("gmail", "send_email", user_input)

               # ─── CALENDAR (catches typos like "calender") ───
        if any(w in input_lower for w in [
            "calendar", "calender", "calander", "calandar",
            "schedule", "meeting", "appointment", "event", "agenda",
            "my events", "my schedule", "whats on", "what's on",
            "how's my", "hows my", "my day",
        ]):
            if any(w in input_lower for w in ["add", "create", "schedule",
                    "book", "block", "set up", "new"]):
                return self._quick_plan("calendar", "create_event", user_input,
                                         needs_confirmation=True)
            if any(w in input_lower for w in ["delete", "remove", "cancel"]):
                return self._quick_plan("calendar", "remove_event", user_input,
                                         needs_confirmation=True)
            
            # For listing events, extract date params
            params = {"query": user_input}
            
            # Try to extract specific date
            import re as _re
            from datetime import datetime as _dt, timedelta as _td
            now = _dt.now()
            
            # "for 13th february", "on march 5", "february 13"
            date_match = _re.search(
                r'(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?'
                r'(january|february|march|april|may|june|july|august|september|october|november|december)',
                input_lower
            )
            if not date_match:
                date_match = _re.search(
                    r'(january|february|march|april|may|june|july|august|september|october|november|december)'
                    r'\s+(\d{1,2})(?:st|nd|rd|th)?',
                    input_lower
                )
                if date_match:
                    # Swap groups: month first, then day
                    month_str = date_match.group(1)
                    day = int(date_match.group(2))
                else:
                    month_str = None
                    day = None
            else:
                day = int(date_match.group(1))
                month_str = date_match.group(2)
            
            if month_str and day:
                months = {
                    "january": 1, "february": 2, "march": 3, "april": 4,
                    "may": 5, "june": 6, "july": 7, "august": 8,
                    "september": 9, "october": 10, "november": 11, "december": 12,
                }
                month = months.get(month_str, now.month)
                year = now.year
                # If the date is in the past, assume next year
                try:
                    target = _dt(year, month, day)
                    if target.date() < now.date():
                        target = _dt(year + 1, month, day)
                    params["date"] = target.strftime("%Y-%m-%d")
                except ValueError:
                    pass
            
            # "today", "tomorrow"
            elif "today" in input_lower:
                params["date"] = now.strftime("%Y-%m-%d")
            elif "tomorrow" in input_lower:
                params["date"] = (now + _td(days=1)).strftime("%Y-%m-%d")
            
            plan = self._quick_plan("calendar", "list_events", user_input)
            plan["execution_plan"][0]["params"] = params
            return plan

        # ─── REMINDER ───
        if any(w in input_lower for w in ["remind", "reminder", "don't forget"]):
            if any(w in input_lower for w in ["list", "show", "what", "all", "pending"]):
                return self._quick_plan("reminder", "list", user_input)
            if any(w in input_lower for w in ["delete", "remove", "cancel", "done"]):
                return self._quick_plan("reminder", "remove", user_input)
            return self._quick_plan("reminder", "add", user_input)

               # ─── CALCULATOR ───
        if any(w in input_lower for w in ["calculate", "what is", "how much",
                "math", "solve"]):
            # Check if it's a unit conversion first
            import re as _re
            is_conversion = _re.search(
                r'\d+\s*\w+\s+(?:to|in|into)\s+\w+', input_lower
            )
            if is_conversion or any(w in input_lower for w in [
                "convert", "miles", "km", "celsius", "fahrenheit",
                "pounds", "kg", "feet", "meters", "inches", "gallons",
                "liters", "mph", "kph",
            ]):
                return self._quick_plan("unit_converter", "convert", user_input)
            if any(w in input_lower for w in ["solve", "equation", "find x"]):
                return self._quick_plan("calculator", "solve", user_input)
            return self._quick_plan("calculator", "calculate", user_input)

               # ─── MUSIC ───
        if any(w in input_lower for w in ["play", "music", "song", "spotify",
                "pause", "stop music", "resume"]):
            if any(w in input_lower for w in ["stop", "pause"]):
                return self._quick_plan("music", "pause_music", user_input)
            if any(w in input_lower for w in ["resume", "continue", "unpause"]):
                return self._quick_plan("music", "resume_music", user_input)
            if any(w in input_lower for w in ["skip", "next"]):
                return self._quick_plan("music", "next_track", user_input)
            if any(w in input_lower for w in ["previous", "prev", "back"]):
                return self._quick_plan("music", "previous_track", user_input)
            if any(w in input_lower for w in ["what's playing", "whats playing",
                    "current song", "now playing", "currently playing"]):
                return self._quick_plan("music", "current_track", user_input)
            if any(w in input_lower for w in ["volume"]):
                return self._quick_plan("music", "set_volume", user_input)
            if any(w in input_lower for w in ["search", "find song", "look for"]):
                return self._quick_plan("music", "search_music", user_input)
            if any(w in input_lower for w in ["shuffle"]):
                return self._quick_plan("music", "toggle_shuffle", user_input)
            if any(w in input_lower for w in ["repeat", "loop"]):
                return self._quick_plan("music", "toggle_repeat", user_input)
            if any(w in input_lower for w in ["my playlist", "my playlists", "show playlist"]):
                return self._quick_plan("music", "list_playlists", user_input)
            if any(w in input_lower for w in ["liked songs", "liked", "my songs", "favorites", "favourites"]):
                return self._quick_plan("music", "play_liked", user_input)
            if any(w in input_lower for w in ["add to playlist", "save to playlist", "add this"]):
                return self._quick_plan("music", "add_to_playlist", user_input)
            if any(w in input_lower for w in [
                "random", "surprise", "anything", "whatever",
                "something random", "any song", "some song",
                "surprise me", "random song",
            ]):
                return self._quick_plan("music", "play_random", user_input)
            return self._quick_plan("music", "play_music", user_input)
        

        # ─── NEWS ───
        if any(w in input_lower for w in ["news", "headlines", "what's happening"]):
            return self._quick_plan("news", "get_headlines", user_input)

        # ─── FUN ───
        if any(w in input_lower for w in ["joke", "fun fact", "motivat", "quote"]):
            return self._quick_plan("quotes", "get_quote", user_input)

        # ─── MAPS ───
        if any(w in input_lower for w in ["directions", "navigate", "how to get",
                "distance", "how far", "route to"]):
            return self._quick_plan("maps", "get_directions", user_input)

        # ─── BIRTHDAY ───
        if any(w in input_lower for w in ["birthday"]):
            if any(w in input_lower for w in ["add", "set", "save", "remember"]):
                return self._quick_plan("birthday", "add", user_input)
            return self._quick_plan("birthday", "list", user_input)

        # ─── CONTACTS ───
        if any(w in input_lower for w in ["contact", "phone number"]):
            if any(w in input_lower for w in ["add", "save", "new"]):
                return self._quick_plan("contacts", "add", user_input)
            if any(w in input_lower for w in ["find", "search", "look up"]):
                return self._quick_plan("contacts", "search", user_input)
            return self._quick_plan("contacts", "list", user_input)

        # ─── DOCUMENTS ───
        if any(w in input_lower for w in ["create pdf", "make pdf", "generate pdf"]):
            return self._quick_plan("pdf", "create", user_input)
        if any(w in input_lower for w in ["create doc", "word doc", "make document"]):
            return self._quick_plan("word", "create", user_input)
        if any(w in input_lower for w in ["create excel", "spreadsheet", "make excel"]):
            return self._quick_plan("excel", "create", user_input)
        if any(w in input_lower for w in ["create presentation", "powerpoint", "pptx", "make slides"]):
            return self._quick_plan("powerpoint", "create", user_input)

        # ─── CODE ───
        if any(w in input_lower for w in ["write code", "code for", "program",
                "script", "function"]):
            return self._quick_plan("code_helper", "write_code", user_input)
        if any(w in input_lower for w in ["explain code", "what does this code"]):
            return self._quick_plan("code_helper", "explain_code", user_input)
        if any(w in input_lower for w in ["debug", "fix code", "fix this"]):
            return self._quick_plan("code_helper", "debug_code", user_input)

        # ─── RECIPE ───
        if any(w in input_lower for w in ["recipe", "cook", "how to make"]):
            return self._quick_plan("recipe", "suggest", user_input)

        # ─── TRAVEL ───
        if any(w in input_lower for w in ["flight", "fly to", "airplane"]):
            return self._quick_plan("flight", "search", user_input)
        if any(w in input_lower for w in ["hotel", "stay", "accommodation"]):
            return self._quick_plan("hotel", "search", user_input)
        if any(w in input_lower for w in ["itinerary", "trip plan", "travel plan"]):
            return self._quick_plan("itinerary", "plan", user_input)

        # ─── ENTERTAINMENT ───
        if any(w in input_lower for w in ["movie", "film", "watch"]):
            return self._quick_plan("entertainment", "recommend_movie", user_input)
        if any(w in input_lower for w in ["book", "read", "novel"]):
            return self._quick_plan("entertainment", "recommend_book", user_input)

        # Default — needs full reasoning
        return None
    
    def _extract_city_from_text(self, text: str) -> str:
        """Extract city name from text for weather queries."""
        text = text.strip().rstrip("?!.")
        strip_words = [
            "whats", "what's", "what", "is", "the", "how", "hows", "how's",
            "current", "currently", "today", "now", "weather", "temperature",
            "forecast", "rain", "sunny", "check", "get", "show", "tell",
            "me", "give", "please", "pls", "can", "you", "in", "for",
            "at", "of", "my", "a", "an", "yes", "yeah", "ok",
        ]

        # "weather in X"
        for prep in ["in ", "for ", "at ", "of "]:
            if f"weather {prep}" in text:
                city = text.split(f"weather {prep}", 1)[1].strip()
                for s in ["today", "now", "please", "pls"]:
                    city = city.replace(s, "").strip()
                if city:
                    return city.title()

        # "X weather"
        if "weather" in text:
            parts = text.split("weather")
            before = parts[0].strip()
            after = parts[1].strip() if len(parts) > 1 else ""

            # Check before
            words = [w for w in before.split() if w not in strip_words and len(w) > 1]
            if words:
                return " ".join(words).title()

            # Check after
            words = [w for w in after.split() if w not in strip_words and len(w) > 1]
            if words:
                return " ".join(words).title()

        # Strip everything common, what's left is city
        words = [w for w in text.split() if w not in strip_words and len(w) > 1]
        if words:
            return " ".join(words).title()

        return ""

    def _quick_plan(
        self, tool: str, action: str, user_input: str,
        needs_confirmation: bool = False,
    ) -> Dict[str, Any]:
        """Build a quick single-tool plan."""
        return {
            "understanding": user_input,
            "complexity": "simple",
            "needs_clarification": False,
            "clarification_question": None,
            "reasoning_steps": [f"Use {tool}.{action}"],
            "tools_needed": [tool],
            "execution_plan": [
                {
                    "step": 1,
                    "tool": tool,
                    "action": action,
                    "params": {"query": user_input},
                    "depends_on": None,
                    "needs_confirmation": needs_confirmation,
                }
            ],
            "response_template": None,
            "confidence": 0.85,
        }