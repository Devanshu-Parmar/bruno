"""
BRUNO — Itinerary Tool
AI-powered trip itinerary generation using local LLM.
"""

import re
from typing import Dict, Any

from tools.base_tool import BaseTool


class ItineraryTool(BaseTool):
    name = "itinerary"
    description = "Create complete trip itineraries with day-by-day plans."
    category = "travel"
    actions = {
        "create_itinerary": "Create a trip itinerary",
        "quick_plan": "Get a quick travel plan overview",
    }

    def __init__(self):
        super().__init__()
        self._llm = None

    async def initialize(self):
        try:
            from core.llm.model_manager import ModelManager
            self._llm = ModelManager()
        except Exception:
            pass
        self._initialized = True

    def create_itinerary(
        self,
        destination: str = "",
        days: int = 0,
        interests: str = "",
        budget: str = "moderate",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a detailed day-by-day itinerary."""
        if query and not destination:
            destination, days, interests, budget = self._parse_itinerary_query(query)

        if not destination:
            return {
                "formatted": (
                    "Where are you planning to travel? Examples:\n"
                    "  - 'plan a 5 day trip to Goa'\n"
                    "  - '3 day itinerary for Paris'\n"
                    "  - 'plan a weekend trip to Manali with adventure activities'"
                )
            }

        days = days or 3  # default

        if not self._llm or not self._llm.is_available:
            return {"formatted": f"LLM not available. Search '{destination} {days} day itinerary' online."}

        interest_str = f"Focus on: {interests}. " if interests else ""
        budget_str = f"Budget level: {budget}. " if budget else ""

        messages = [
            {"role": "system", "content": (
                "You are an expert travel planner. Create a detailed day-by-day itinerary.\n\n"
                "FORMAT (use this exactly):\n\n"
                "Day 1: [Theme for the day]\n"
                "Morning:\n"
                "- Activity with location name and timing\n"
                "- Breakfast recommendation with restaurant name\n\n"
                "Afternoon:\n"
                "- Activity with location and timing\n"
                "- Lunch recommendation\n\n"
                "Evening:\n"
                "- Activity or experience\n"
                "- Dinner recommendation\n\n"
                "Estimated cost for the day: $XX-$XX\n\n"
                "RULES:\n"
                "- Be specific with place names, timings, and costs\n"
                "- Include travel tips between locations\n"
                "- Suggest realistic timings\n"
                "- Add a 'Pro Tips' section at the end\n"
                "- Use plain text only, no markdown bold/italic\n"
                "- Keep each day concise but practical\n"
                "- ONLY write about the EXACT destination specified"
            )},
            {"role": "user", "content": (
                f"Create a {days}-day trip itinerary for {destination}. "
                f"{interest_str}{budget_str}"
                f"Include activities, restaurants, estimated costs, and travel tips. "
                f"Only write about {destination}."
            )},
        ]

        result = self._llm.chat(
            messages=messages, temperature=0.7, max_tokens=1500
        )
        content = result.get("content", "")

        formatted = (
            f"🗺️ {days}-Day Itinerary: {destination.title()}\n"
            f"{'=' * 40}\n\n"
            f"{content}"
        )

        return {
            "success": True,
            "destination": destination,
            "days": days,
            "budget": budget,
            "interests": interests,
            "formatted": formatted,
        }
    
    def quick_plan(
        self, destination: str = "", query: str = "", **kwargs
    ) -> Dict[str, Any]:
        """Quick travel overview — highlights + essentials."""
        dest = destination or ""
        
        if not dest and query:
            # Extract destination directly from query
            dest = self._extract_destination(query)
        
        if not dest:
            dest, _, _, _ = self._parse_itinerary_query(query)

        if not dest:
            return {"formatted": "Which destination do you want a quick plan for?"}

        if not self._llm or not self._llm.is_available:
            return {"formatted": f"Search '{dest} travel guide' for a quick overview."}

        messages = [
            {"role": "system", "content": (
                "Give a quick travel overview for the destination. Include:\n"
                "- Best time to visit\n"
                "- Top 5 must-see attractions\n"
                "- Recommended duration\n"
                "- Average daily budget\n"
                "- Key travel tips (3-4 tips)\n"
                "- How to get there\n\n"
                "Keep it concise and practical. Use plain text only.\n"
                "IMPORTANT: Only write about the EXACT destination specified. "
                "Do NOT write about any other city or country."
            )},
            {"role": "user", "content": f"Quick travel guide for {dest}. Only write about {dest}."},
        ]

        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=600)
        content = result.get("content", "")

        formatted = (
            f"🗺️ Quick Guide: {dest.title()}\n"
            f"{'=' * 35}\n\n"
            f"{content}"
        )

        return {
            "success": True,
            "destination": dest,
            "formatted": formatted,
        }
    
    def _extract_destination(self, query: str) -> str:
        """Extract just the destination from a travel query."""
        query_lower = query.lower().strip()
        
        # Remove common prefixes
        prefixes = [
            "quick travel guide for ", "quick guide for ", "quick plan for ",
            "travel guide for ", "guide for ", "overview of ",
            "quick travel guide to ", "quick guide to ", "quick plan to ",
            "travel guide to ", "guide to ", "overview for ",
            "tell me about ", "what to do in ", "things to do in ",
            "highlights of ", "about ",
        ]
        
        for prefix in prefixes:
            if query_lower.startswith(prefix):
                dest = query_lower[len(prefix):].strip()
                # Clean trailing words
                for suffix in [" please", " pls", " thanks", " trip", " travel"]:
                    dest = dest.replace(suffix, "").strip()
                return dest.strip().rstrip(".")
        
        return ""

    def _parse_itinerary_query(self, query: str) -> tuple:
        """Parse natural language itinerary request."""
        query_lower = query.lower().strip()
        destination = ""
        days = 0
        interests = ""
        budget = "moderate"

        # Extract days
        days_match = re.search(r'(\d+)\s*(?:day|night|d)\b', query_lower)
        if days_match:
            days = int(days_match.group(1))
            query_lower = query_lower[:days_match.start()] + query_lower[days_match.end():]

        # "weekend" = 2 days
        if "weekend" in query_lower:
            days = days or 2
            query_lower = query_lower.replace("weekend", "").strip()

        # "week" = 7 days
        if "week" in query_lower and days == 0:
            days = 7
            query_lower = query_lower.replace("week", "").strip()

        # Extract budget
        budget_map = {
            "budget": "budget", "cheap": "budget", "backpack": "budget",
            "mid-range": "mid-range", "moderate": "mid-range",
            "luxury": "luxury", "premium": "luxury", "lavish": "luxury",
        }
        for keyword, budget_cat in budget_map.items():
            if keyword in query_lower:
                budget = budget_cat
                query_lower = query_lower.replace(keyword, "").strip()
                break

        # Extract interests (after "with" or "including" or "focus on")
        interest_match = re.search(
            r'(?:with|including|focus on|interested in|for)\s+(.+?)(?:\s+in\s+|\s+to\s+|\s+for\s+|$)',
            query_lower
        )
        if interest_match:
            interests = interest_match.group(1).strip()
            query_lower = query_lower[:interest_match.start()] + query_lower[interest_match.end():]

        # Clean prefixes to find destination
        for prefix in [
            "plan a trip to ", "plan trip to ", "plan a to ",
            "create an itinerary for ", "create itinerary for ",
            "itinerary for ", "trip to ", "travel to ",
            "plan for ", "plan ", "visit to ", "visit ",
            "trip plan for ", "travel plan for ",
            "create a trip to ", "make an itinerary for ",
            "make a plan for ", "suggest itinerary for ",
        ]:
            if query_lower.startswith(prefix):
                query_lower = query_lower[len(prefix):]
                break

        # Clean remaining
        for suffix in [" please", " pls", " thanks", " trip", " plan", " itinerary"]:
            query_lower = query_lower.replace(suffix, "").strip()

        for filler in [" a ", " an ", " the ", " my "]:
            query_lower = query_lower.replace(filler, " ").strip()

        destination = query_lower.strip().rstrip(".")

        return destination, days, interests, budget