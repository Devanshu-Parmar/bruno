"""
BRUNO — Hotel Tool
Hotel search and comparison using LLM + free APIs.
"""

import re
from typing import Dict, Any

from tools.base_tool import BaseTool


class HotelTool(BaseTool):
    name = "hotel"
    description = "Search and compare hotels for a destination."
    category = "travel"
    actions = {
        "search_hotels": "Search hotels for a destination",
        "compare_hotels": "Compare hotel options for a destination",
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

    def search_hotels(
        self, destination: str = "", query: str = "",
        budget: str = "", nights: int = 0, **kwargs
    ) -> Dict[str, Any]:
        """Search hotels for a destination."""
        dest = destination or ""
        if not dest and query:
            dest, budget, nights = self._parse_hotel_query(query)

        if not dest:
            return {
                "formatted": (
                    "Where are you looking for hotels? Examples:\n"
                    "  - 'hotels in Goa'\n"
                    "  - 'budget hotels in Mumbai for 3 nights'\n"
                    "  - 'luxury hotels near Taj Mahal'"
                )
            }

        if not self._llm or not self._llm.is_available:
            return self._static_hotel_response(dest)

        budget_str = f"Budget: {budget}. " if budget else ""
        nights_str = f"For {nights} nights. " if nights > 0 else ""

        messages = [
            {"role": "system", "content": (
                "You are a hotel search assistant. Suggest 5 hotels for the destination.\n"
                "For EACH hotel provide:\n"
                "- Hotel name\n"
                "- Star rating (1-5)\n"
                "- Price range per night (in local currency + USD)\n"
                "- Key features (2-3 bullet points)\n"
                "- Location/area within the city\n\n"
                "Format each hotel clearly with numbering.\n"
                "Include a mix of budget, mid-range, and luxury options.\n"
                "Use plain text only. No markdown bold/italic."
            )},
            {"role": "user", "content": (
                f"Suggest 5 hotels in {dest}. {budget_str}{nights_str}"
                f"Include price ranges and key features."
            )},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=800)
        content = result.get("content", "")

        formatted = (
            f"🏨 Hotels in {dest.title()}\n\n"
            f"{content}\n\n"
            f"🔍 Book on:\n"
            f"  - booking.com\n"
            f"  - hotels.com\n"
            f"  - makemytrip.com\n"
            f"  - agoda.com"
        )

        return {
            "success": True,
            "destination": dest,
            "formatted": formatted,
        }

    def compare_hotels(
        self, destination: str = "", query: str = "", **kwargs
    ) -> Dict[str, Any]:
        """Compare hotel options (detailed comparison)."""
        dest = destination or ""
        if not dest and query:
            dest, _, _ = self._parse_hotel_query(query)

        if not dest:
            return {"formatted": "Which city should I compare hotels for?"}

        if not self._llm or not self._llm.is_available:
            return self._static_hotel_response(dest)

        messages = [
            {"role": "system", "content": (
                "You are a hotel comparison expert. Compare 4 hotels across categories.\n"
                "Create a comparison with these columns:\n"
                "- Hotel Name | Stars | Price/Night | Location | Best For\n\n"
                "Then add a brief recommendation:\n"
                "- Best Budget: ...\n"
                "- Best Value: ...\n"
                "- Best Luxury: ...\n"
                "- Best Location: ...\n\n"
                "Use plain text only. Be specific with prices."
            )},
            {"role": "user", "content": f"Compare hotels in {dest} across different budgets."},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=800)
        content = result.get("content", "")

        formatted = (
            f"🏨 Hotel Comparison: {dest.title()}\n\n"
            f"{content}\n\n"
            f"💡 Tip: Check booking.com and makemytrip.com for current deals."
        )

        return {
            "success": True,
            "destination": dest,
            "formatted": formatted,
        }

    def _parse_hotel_query(self, query: str) -> tuple:
        """Parse natural language hotel query."""
        query_lower = query.lower().strip()
        destination = ""
        budget = ""
        nights = 0

        # Clean prefixes
        for prefix in [
            "search hotels in ", "find hotels in ", "hotels in ",
            "search hotels near ", "find hotels near ", "hotels near ",
            "hotel in ", "hotel near ", "compare hotels in ",
            "search for hotels in ", "look for hotels in ",
        ]:
            if query_lower.startswith(prefix):
                query_lower = query_lower[len(prefix):]
                break

        # Extract nights
        nights_match = re.search(r'(\d+)\s*nights?', query_lower)
        if nights_match:
            nights = int(nights_match.group(1))
            query_lower = query_lower[:nights_match.start()] + query_lower[nights_match.end():]

        # Extract budget
        budget_keywords = {
            "budget": "budget", "cheap": "budget", "affordable": "budget",
            "mid-range": "mid-range", "moderate": "mid-range", "mid range": "mid-range",
            "luxury": "luxury", "premium": "luxury", "5 star": "luxury",
            "five star": "luxury", "expensive": "luxury",
        }
        for keyword, budget_cat in budget_keywords.items():
            if keyword in query_lower:
                budget = budget_cat
                query_lower = query_lower.replace(keyword, "").strip()
                break

        # Clean remaining text
        for word in ["for", "about", "around", "please", "pls", "thanks"]:
            query_lower = query_lower.replace(f" {word} ", " ").strip()

        destination = query_lower.strip().rstrip(".")

        return destination, budget, nights

    def _static_hotel_response(self, dest: str) -> Dict[str, Any]:
        """Fallback when LLM not available."""
        return {
            "formatted": (
                f"🏨 Hotels in {dest.title()}\n\n"
                f"LLM not available for detailed suggestions.\n"
                f"Search these sites for best rates:\n"
                f"  - booking.com/searchresults.html?ss={dest.replace(' ', '+')}\n"
                f"  - makemytrip.com\n"
                f"  - hotels.com\n"
                f"  - agoda.com"
            )
        }