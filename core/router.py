"""
BRUNO — Intent Router
Classifies user intent and routes to the appropriate handler.
Fast heuristic-first, LLM fallback for ambiguous cases.
"""

import re
from typing import Optional, Dict, Any, List

from config import settings
from config.logging_config import get_logger

logger = get_logger("core.router")


# ─── INTENT CATEGORIES ───
INTENTS = [
    "weather", "email", "calendar", "reminder", "contacts",
    "document", "news", "calculate", "code", "recipe",
    "entertainment", "fun", "maps", "travel", "music",
    "fitness", "birthday", "whatsapp", "system",
    "conversation", "memory", "proactive", "trip_planning",
]

# ─── KEYWORD PATTERNS FOR FAST CLASSIFICATION ───
INTENT_PATTERNS = {
    "weather": [
        r"\bweather\b", r"\btemperature\b", r"\bforecast\b",
        r"\brain\b", r"\bsunny\b", r"\bcloudy\b", r"\bhumidity\b",
        r"\bhot\b.*(?:outside|today|tomorrow)", r"\bcold\b.*(?:outside|today|tomorrow)",
    ],
    "email": [
        r"\bemail\b", r"\bmail\b", r"\binbox\b", r"\bgmail\b",
        r"\bsend\b.*\b(?:mail|message|email)\b",
        r"\bread\b.*\b(?:mail|email)\b",
        r"\breply\b.*\b(?:mail|email|to)\b",
        r"\bdraft\b", r"\bcompose\b",
    ],
    "calendar": [
        r"\bcalend[ae]r\b", r"\bcalander\b", r"\bschedule\b", r"\bmeeting\b",
        r"\bappointment\b", r"\bevent\b",
        r"\bwhat'?s\s+on\b", r"\bwhat\s+do\s+i\s+have\b",
        r"\bmy\s+(?:day|agenda)\b",
        r"\bhow'?s?\s+my\s+(?:calendar|calender|schedule|day)\b",
    ],
    "reminder": [
        r"\bremind\b", r"\breminder\b", r"\balarm\b",
        r"\bdon'?t forget\b", r"\btimer\b",
        r"\bwake\b.*\bme\b",
    ],
    "contacts": [
        r"\bcontact\b", r"\bphone\s?number\b",
        r"\bwhat'?s\b.*\bnumber\b",
        r"\bcall\b.*\b(?:number|phone)\b",
    ],
    "document": [
        r"\b(?:create|make|generate)\b.*\b(?:pdf|document|doc|word|excel|spreadsheet|powerpoint|presentation|pptx)\b",
        r"\bpdf\b", r"\bdocx?\b", r"\bxlsx?\b", r"\bpptx?\b",
    ],
    "news": [
        r"\bnews\b", r"\bheadlines?\b",
        r"\bwhat'?s happening\b", r"\bcurrent events?\b",
        r"\blatest\b.*\bnews\b",
    ],
    "calculate": [
        r"\bcalculat\b", r"\bcompute\b",
        r"\bhow\s+(?:much|many)\b.*\b(?:is|are)\b",
        r"\bconvert\b", r"\bwhat\s+is\s+\d+\b",
        r"\d+\s*[\+\-\*\/\×\÷]\s*\d+",
    ],
    "code": [
        r"\bcode\b", r"\bprogram\b", r"\bscript\b",
        r"\bdebug\b", r"\bfunction\b", r"\bclass\b",
        r"\bpython\b", r"\bjavascript\b", r"\bjava\b",
        r"\bwrite\b.*\bcode\b", r"\bfix\b.*\bbug\b",
        r"\bregex\b", r"\bsql\b.*\bquery\b",
        r"\bunit\s+test\b", r"\boptimize\b.*\bcode\b",
    ],
    "recipe": [
        r"\brecipe\b", r"\bcook\b", r"\bhow\s+to\s+make\b",
        r"\bingredients?\b", r"\bmeal\s+plan\b",
        r"\bwhat\s+(?:can|should)\s+i\s+(?:cook|make|eat)\b",
        r"\bquick\s+(?:meal|recipe|dinner|lunch)\b",
        r"\bhealthy\s+(?:meal|recipe|food)\b",
        r"\bsubstitute\s+for\b",
        r"\bcuisine\b",
    ],
    "entertainment": [
        r"\bmovie\b", r"\bfilm\b", r"\bbook\b",
        r"\btv\s?show\b", r"\bseries\b", r"\banime\b",
        r"\bwatch\b(?!.*\bplaying\b)",
        r"\brecommend\b", r"\bsuggest\b",
        r"\bwhat\s+(?:should|can)\s+i\s+(?:watch|read)\b",
        r"\bsomething\s+to\s+(?:watch|read)\b",
        r"\bpodcast\b", r"\bgame\b.*\brecommend\b",
        r"\btrending\b.*\b(?:movie|show|book)\b",
        r"\breview\b.*\b(?:movie|book|show|film)\b",
    ],
    "fun": [
        r"\bjoke\b", r"\bfun\s?fact\b", r"\bfunny\b",
        r"\bmotivat\b", r"\binspir\b", r"\bquote\b",
        r"\btell\s+me\s+(?:a\s+)?(?:joke|something\s+funny)\b",
        r"\bmake\s+me\s+laugh\b",
        r"\briddle\b", r"\btongue\s+twister\b",
        r"\bwould\s+you\s+rather\b",
        r"\broast\b.*\bme\b",
        r"\bfact\b", r"\btrivia\b",
    ],
    "maps": [
        r"\bdirection\b", r"\bnavigate?\b", r"\broute\b",
        r"\bhow\s+(?:to\s+)?(?:get|go)\s+to\b",
        r"\bdistance\b.*\bfrom\b", r"\btraffic\b",
    ],
    "travel": [
        r"\btrip\b", r"\btravel\b", r"\bflight\b",
        r"\bhotel\b", r"\bbooking?\b", r"\bitinerary\b",
        r"\bvacation\b", r"\bplan\b.*\btrip\b",
    ],
    "music": [
        r"\bplay\b.*\b(?:music|song|track|album|playlist)\b",
        r"\bplay\b\s+\w+",
        r"\bspotify\b",
        r"\bpause\b.*\b(?:music|song|the)\b",
        r"\bpause\b$",
        r"\bresume\b.*\b(?:music|song|the)\b",
        r"\bresume\b$",
        r"\bnext\s+(?:song|track)\b",
        r"\bskip\b.*\b(?:song|track|this)\b",
        r"\bskip\b$",
        r"\bstop\b.*\b(?:music|song|playing)\b",
        r"\bwhat'?s?\s+playing\b",
        r"\bcurrently\s+playing\b",
        r"\bnow\s+playing\b",
        r"\bvolume\b",
    ],
    "fitness": [
        r"\bworkout\b", r"\bexercise\b", r"\bfitness\b",
        r"\bsteps?\b", r"\bcalories?\b", r"\bhealth\b",
    ],
    "birthday": [
        r"\bbirthday\b", r"\bborn\b.*\bwhen\b",
        r"\bwhen\b.*\bborn\b",
    ],
    "whatsapp": [
        r"\bwhatsapp\b", r"\bwa\s+message\b",
        r"\bsend\b.*\bwhatsapp\b", r"\bwhatsapp\b.*\b(?:send|read|check)\b",
    ],
    "system": [
        r"\bvolume\b", r"\bbrightness\b", r"\bshutdown\b",
        r"\brestart\b", r"\bmute\b", r"\bunmute\b",
    ],
    "memory": [
        r"\bremember\b.*\b(?:when|that|what)\b",
        r"\bdo\s+you\s+remember\b", r"\blast\s+time\b",
        r"\bwe\s+(?:talked|discussed)\b",
        r"\bforget\b.*\babout\b",
    ],
    "conversation": [
        r"\b(?:hello|hi|hey|greetings?)\b",
        r"\bhow\s+are\s+you\b", r"\bwhat'?s\s+up\b",
        r"\bthanks?\b", r"\bthank\s+you\b",
        r"\bgoodbye\b", r"\bbye\b", r"\bsee\s+you\b",
        r"\bwho\s+are\s+you\b", r"\bwhat\s+can\s+you\s+do\b",
        r"\byour\s+name\b",
    ],
}


class Router:
    """
    Intent classifier and router.

    Strategy:
    1. Priority overrides (single-word commands, "play X", etc.)
    2. Regex pattern matching (instant, no LLM needed)
    3. If ambiguous or no match, use LLM classification
    4. Cache recent classifications for speed
    """

    def __init__(self, model_manager=None):
        self.llm = model_manager
        self._compiled_patterns = self._compile_patterns()
        self._cache: Dict[str, str] = {}
        self._cache_max = 200
        logger.info("Router initialized")

    def _compile_patterns(self) -> Dict[str, List[re.Pattern]]:
        """Pre-compile regex patterns for speed."""
        compiled = {}
        for intent, patterns in INTENT_PATTERNS.items():
            compiled[intent] = [
                re.compile(p, re.IGNORECASE) for p in patterns
            ]
        return compiled

    def classify(
        self,
        user_input: str,
        use_llm_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Classify user intent.

        Returns:
            {
                "intent": "category_name",
                "confidence": 0.0-1.0,
                "method": "priority" | "pattern" | "llm" | "cache" | "default",
                "matched_patterns": [...]
            }
        """
        text = user_input.strip()

        if not text:
            return {
                "intent": "conversation",
                "confidence": 0.0,
                "method": "empty",
                "matched_patterns": [],
            }

        text_lower = text.lower()

        # ══════════════════════════════════════════
        # PRIORITY OVERRIDES (before pattern matching)
        # These catch unambiguous commands instantly
        # ══════════════════════════════════════════

        # ── "play X" → music (unless "play a game") ──
        if text_lower.startswith("play "):
            non_music = ["game", "video", "movie", "film", "trailer", "clip"]
            if not any(w in text_lower for w in non_music):
                return {
                    "intent": "music",
                    "confidence": 0.90,
                    "method": "priority",
                    "matched_patterns": ["play_command"],
                }

        # ── Single-word playback controls → music ──
                # ── Single-word playback controls → music ──
        playback_words = {
            "pause", "resume", "skip", "stop", "next", "previous",
            "prev", "back", "unpause", "continue", "forward",
            # Common typos
            "nextt", "nextr", "nxt", "nex", "skp", "skiip",
            "paus", "pausee", "stopp", "stp",
            "resum", "resumee", "prvious", "previus",
            "bak", "bakc",
        }
        if text_lower.strip() in playback_words:
            return {
                "intent": "music",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["playback_control"],
            }

        # ── Volume / shuffle / repeat → music ──
        if "volume" in text_lower or text_lower.startswith("set vol") or text_lower.startswith("vol "):
            return {
                "intent": "music",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["volume_control"],
            }

        if any(w in text_lower for w in ["shuffle", "repeat", "loop"]):
            return {
                "intent": "music",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["playback_mode"],
            }

        # ── "next song/track", "previous song" → music ──
        if any(p in text_lower for p in [
            "next song", "next track", "skip song", "skip track",
            "previous song", "previous track",
        ]):
            return {
                "intent": "music",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["track_control"],
            }

        # ── "what's playing" → music ──
        if any(p in text_lower for p in [
            "what's playing", "whats playing", "now playing",
            "currently playing", "what song",
        ]):
            return {
                "intent": "music",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["now_playing"],
            }

        # ── Jokes / fun / quotes → fun (high priority) ──
        if any(p in text_lower for p in [
            "tell me a joke", "tell a joke", "make me laugh",
            "tell me something funny", "say something funny",
            "tell me a fun fact", "fun fact", "give me a fact",
            "motivational quote", "inspire me", "motivate me",
            "tell me a riddle", "tongue twister",
            "would you rather", "roast me",
            "tell me a quote", "give me a quote",
        ]):
            return {
                "intent": "fun",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["fun_direct"],
            }

        # ── Recipe / cooking → recipe (high priority) ──
        if any(p in text_lower for p in [
            "recipe for", "recipe of", "how to make",
            "how to cook", "what can i cook",
            "what should i eat", "what can i make",
            "meal plan", "quick recipe", "healthy recipe",
            "suggest a recipe", "give me a recipe",
            "substitute for", "cooking tip",
        ]):
            return {
                "intent": "recipe",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["recipe_direct"],
            }

        # ── Recommendations → entertainment (high priority) ──
        if any(p in text_lower for p in [
            "recommend a movie", "recommend a book",
            "recommend a show", "recommend a game",
            "recommend an anime", "recommend a podcast",
            "suggest a movie", "suggest a book",
            "suggest a show", "suggest a game",
            "what should i watch", "what should i read",
            "something to watch", "something to read",
            "movie recommendation", "book recommendation",
            "good movie", "good book", "good show",
            "what to watch", "what to read",
        ]):
            return {
                "intent": "entertainment",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["entertainment_direct"],
            }

        # ── Code help → code (high priority) ──
        if any(p in text_lower for p in [
            "write code", "write a code", "write python",
            "write javascript", "write java", "write sql",
            "debug this", "fix this code", "explain this code",
            "review this code", "optimize this code",
            "convert this code", "write regex",
            "write a function", "write a script",
            "write a program", "code for",
            "python code", "javascript code",
        ]):
            return {
                "intent": "code",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["code_direct"],
            }
        
                # ── Flight tracking → travel (high priority) ──
        # Catch flight numbers like "6E826", "AI101", "BA142", "track 6E826"
        if re.search(r'\b(?:track|status|where\s+is)\b.*\b[A-Za-z]{1,2}\s*\d{1,4}\b', text_lower) or \
           re.search(r'\b(?:track|status|where\s+is)\b.*\bflight\b', text_lower) or \
           re.search(r'\bflight\s+(?:status|track)', text_lower) or \
           re.search(r'\b[A-Za-z]{2}\s*[-]?\s*\d{2,4}\b', text_lower) and \
           any(w in text_lower for w in ["track", "flight", "status", "where is", "landing", "departed", "airborne"]):
            return {
                "intent": "travel",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["flight_tracking"],
            }

        # Also catch bare flight numbers like "6E826" or "AI101" (2 letters + 2-4 digits)
        bare_flight = re.match(r'^[A-Za-z]{1,2}\s*[-]?\s*\d{2,4}$', text_lower.strip())
        if bare_flight:
            return {
                "intent": "travel",
                "confidence": 0.90,
                "method": "priority",
                "matched_patterns": ["bare_flight_number"],
            }

        # ── Trip planning (multi-tool orchestration) → trip_planning ──
        if any(p in text_lower for p in [
            "plan a trip", "plan my trip", "plan a vacation",
            "plan trip to", "plan a tour", "plan my vacation",
            "plan a holiday", "plan my holiday",
        ]):
            if re.search(r'\d+\s*(?:day|night|week)', text_lower) or \
               any(w in text_lower for w in ["next week", "next month", "this weekend", "starting", "from"]):
                return {
                    "intent": "trip_planning",
                    "confidence": 0.95,
                    "method": "priority",
                    "matched_patterns": ["trip_planning_direct"],
                }

        # Also catch: "I want to go to X for 5 days"
        if re.search(r'(?:want|going|planning)\s+to\s+(?:go|visit|travel)', text_lower):
            if re.search(r'\d+\s*(?:day|night|week)', text_lower):
                return {
                    "intent": "trip_planning",
                    "confidence": 0.90,
                    "method": "priority",
                    "matched_patterns": ["trip_planning_intent"],
                }
        
        # ── Directions / maps → maps ──
        if any(p in text_lower for p in [
            "directions from", "directions to", "how to get to",
            "how do i get to", "navigate to", "route from",
            "distance from", "how far is", "traffic from",
            "nearby ", "near me",
        ]):
            return {
                "intent": "maps",
                "confidence": 0.95,
                "method": "priority",
                "matched_patterns": ["maps_direct"],
            }

        # ══════════════════════════════════════════
        # CHECK CACHE
        # ══════════════════════════════════════════
        cache_key = text_lower[:100]
        if cache_key in self._cache:
            cached_intent = self._cache[cache_key]
            logger.debug(f"Cache hit: '{text[:50]}' → {cached_intent}")
            return {
                "intent": cached_intent,
                "confidence": 0.9,
                "method": "cache",
                "matched_patterns": [],
            }

        # ══════════════════════════════════════════
        # PATTERN MATCHING
        # ══════════════════════════════════════════
        scores: Dict[str, float] = {}
        matches: Dict[str, List[str]] = {}

        for intent, patterns in self._compiled_patterns.items():
            matched = []
            for pattern in patterns:
                if pattern.search(text):
                    matched.append(pattern.pattern)

            if matched:
                score = len(matched) / len(patterns)
                scores[intent] = score
                matches[intent] = matched

        if scores:
            best_intent = max(scores, key=scores.get)
            confidence = min(scores[best_intent] + 0.3, 1.0)

            if confidence >= 0.4:
                self._update_cache(cache_key, best_intent)

                logger.debug(
                    f"Pattern match: '{text[:50]}' → {best_intent} "
                    f"(conf={confidence:.2f})"
                )

                return {
                    "intent": best_intent,
                    "confidence": confidence,
                    "method": "pattern",
                    "matched_patterns": matches.get(best_intent, []),
                }

        # ══════════════════════════════════════════
        # LLM FALLBACK
        # ══════════════════════════════════════════
        if use_llm_fallback and self.llm and self.llm.is_available:
            try:
                llm_intent = self.llm.classify(
                    text=text,
                    categories=INTENTS,
                )

                llm_intent_clean = llm_intent.strip().lower()
                if llm_intent_clean in INTENTS:
                    self._update_cache(cache_key, llm_intent_clean)

                    logger.debug(
                        f"LLM classification: '{text[:50]}' → {llm_intent_clean}"
                    )

                    return {
                        "intent": llm_intent_clean,
                        "confidence": 0.75,
                        "method": "llm",
                        "matched_patterns": [],
                    }

            except Exception as e:
                logger.warning(f"LLM classification failed: {e}")

        # ══════════════════════════════════════════
        # DEFAULT: CONVERSATION
        # ══════════════════════════════════════════
        logger.debug(f"No match for: '{text[:50]}' → defaulting to conversation")
        return {
            "intent": "conversation",
            "confidence": 0.3,
            "method": "default",
            "matched_patterns": [],
        }

    def _update_cache(self, key: str, intent: str):
        """Update the classification cache."""
        if len(self._cache) >= self._cache_max:
            oldest_keys = list(self._cache.keys())[: self._cache_max // 4]
            for k in oldest_keys:
                del self._cache[k]
        self._cache[key] = intent

    def get_intent_description(self, intent: str) -> str:
        """Get a human-readable description of an intent."""
        descriptions = {
            "weather": "Weather information request",
            "email": "Email-related task",
            "calendar": "Calendar/scheduling task",
            "reminder": "Set or manage reminders",
            "contacts": "Contact lookup or management",
            "document": "Document creation",
            "news": "News/headlines request",
            "calculate": "Math or conversion",
            "code": "Programming help",
            "recipe": "Recipe/cooking help",
            "entertainment": "Entertainment recommendation",
            "fun": "Fun content (jokes/facts/quotes)",
            "maps": "Navigation/directions",
            "travel": "Travel planning",
            "music": "Music control",
            "fitness": "Fitness/health tracking",
            "birthday": "Birthday management",
            "whatsapp": "WhatsApp messaging",
            "system": "System control",
            "conversation": "General conversation",
            "memory": "Memory recall",
            "proactive": "Proactive monitoring",
            "trip_planning": "Comprehensive trip planning",
        }
        return descriptions.get(intent, f"Unknown intent: {intent}")