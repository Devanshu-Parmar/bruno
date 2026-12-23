"""
BRUNO — Trip Planner
Orchestrates multiple tools to create comprehensive trip plans.
Weather → Calendar → Flights → Hotels → Itinerary → Tips
"""

import re
import json
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List

from config import settings
from config.logging_config import get_logger

logger = get_logger("proactive.trip_planner")


class TripPlanner:
    """
    Smart trip planner that chains multiple tools together.
    
    Flow:
    1. Parse trip details (LLM)
    2. Check weather at destination
    3. Check calendar for conflicts
    4. Search flights
    5. Search hotels
    6. Create itinerary
    7. Generate practical tips
    8. Compile comprehensive response
    9. Store conflicts for follow-up
    """

    def __init__(self, tool_registry, llm, memory=None):
        self.tools = tool_registry
        self.llm = llm
        self.memory = memory
        self._last_conflicts = []
        self._last_trip = {}
        logger.info("TripPlanner initialized")

    async def plan_trip(self, user_input: str, user_profile: str = "") -> Dict[str, Any]:
        """
        Main entry point — orchestrates the full trip planning workflow.
        Returns a comprehensive trip plan.
        """
        logger.info(f"Planning trip from: '{user_input[:80]}'")

        # ═══ STEP 1: Parse trip details ═══
        trip = self._parse_trip_request(user_input, user_profile)
        if not trip.get("destination"):
            return {
                "success": False,
                "needs_info": True,
                "formatted": (
                    "I'd love to help plan your trip! I need a few details:\n"
                    "  - Where do you want to go?\n"
                    "  - How many days?\n"
                    "  - When do you want to leave?\n\n"
                    "Example: 'Plan a 5 day trip to Manali starting April 10'"
                ),
            }

        self._last_trip = trip
        dest = trip["destination"]
        days = trip.get("days", 3)
        start_date = trip.get("start_date", "")
        origin = trip.get("origin", "")

        logger.info(f"Trip parsed: dest={dest}, days={days}, start={start_date}, origin={origin}")

        # ═══ BUILD RESPONSE SECTIONS ═══
        sections = []
        sections.append(f"🗺️ Trip Plan: {dest.title()} ({days} days)")
        if start_date:
            sections.append(f"📅 Starting: {start_date}")
        sections.append("=" * 50)

        # ═══ STEP 2: Weather ═══
        weather_section, weather_data = await self._check_weather(dest)
        if weather_section:
            sections.append(weather_section)

        # ═══ STEP 3: Calendar Conflicts ═══
        conflicts_section, conflicts = await self._check_calendar(start_date, days)
        if conflicts_section:
            sections.append(conflicts_section)
        self._last_conflicts = conflicts

        # ═══ STEP 4: Flights ═══
        if origin:
            flights_section = await self._search_flights(origin, dest)
            if flights_section:
                sections.append(flights_section)

        # ═══ STEP 5: Hotels ═══
        hotels_section = await self._search_hotels(dest, days)
        if hotels_section:
            sections.append(hotels_section)

        # ═══ STEP 6: Itinerary ═══
        itinerary_section = await self._create_itinerary(
            dest, days, trip.get("interests", "")
        )
        if itinerary_section:
            sections.append(itinerary_section)

        # ═══ STEP 7: Smart Tips ═══
        tips_section = self._generate_tips(dest, weather_data, start_date)
        if tips_section:
            sections.append(tips_section)

        # ═══ STEP 8: Conflict Resolution Prompt ═══
        if conflicts:
            sections.append(
                "\n⚠️ You have calendar conflicts during this trip.\n"
                "Want me to reschedule or cancel those events? Just say 'yes'."
            )

        formatted = "\n\n".join(sections)

        return {
            "success": True,
            "destination": dest,
            "days": days,
            "start_date": start_date,
            "has_conflicts": len(conflicts) > 0,
            "conflicts": conflicts,
            "trip_data": trip,
            "formatted": formatted,
        }

    # ════════════════════════════════════════════════════════
    # STEP 1: PARSE TRIP REQUEST
    # ════════════════════════════════════════════════════════

    def _parse_trip_request(self, user_input: str, user_profile: str = "") -> Dict[str, Any]:
        """Use LLM to extract trip details from natural language."""
        # Try to get home city from profile
        home_city = ""
        if user_profile:
            for line in user_profile.split("\n"):
                if "city" in line.lower() or "location" in line.lower() or "home" in line.lower():
                    parts = line.split(":")
                    if len(parts) > 1:
                        home_city = parts[1].strip()
                        break

        prompt = (
            f"Extract trip details from this request. Respond in EXACT JSON format:\n\n"
            f"Request: \"{user_input}\"\n"
            f"User's home city: \"{home_city or 'unknown'}\"\n"
            f"Today's date: {datetime.now().strftime('%Y-%m-%d')}\n\n"
            f'{{\n'
            f'  "destination": "city name",\n'
            f'  "days": 3,\n'
            f'  "start_date": "YYYY-MM-DD or empty",\n'
            f'  "origin": "departure city or empty",\n'
            f'  "interests": "adventure, culture, food, etc or empty",\n'
            f'  "budget": "budget/moderate/luxury"\n'
            f'}}\n\n'
            f"RULES:\n"
            f"- If days not mentioned, default to 3\n"
            f"- If date mentioned like 'April 10', convert to YYYY-MM-DD\n"
            f"- If 'next week', calculate the actual date\n"
            f"- If origin not mentioned, use user's home city\n"
            f"- Respond with ONLY the JSON, nothing else"
        )

        try:
            result = self.llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1, max_tokens=200,
            )
            content = result.get("content", "")

            # Parse JSON from response
            json_match = re.search(r'\{[^{}]+\}', content, re.DOTALL)
            if json_match:
                trip = json.loads(json_match.group())
                return trip

        except Exception as e:
            logger.error(f"Trip parsing error: {e}")

        # Fallback: regex-based extraction
        return self._regex_parse_trip(user_input, home_city)

    def _regex_parse_trip(self, text: str, home_city: str = "") -> Dict[str, Any]:
        """Fallback regex parser for trip details."""
        text_lower = text.lower()
        trip = {
            "destination": "",
            "days": 3,
            "start_date": "",
            "origin": home_city,
            "interests": "",
            "budget": "moderate",
        }

        # Extract days
        days_match = re.search(r'(\d+)\s*(?:day|night)', text_lower)
        if days_match:
            trip["days"] = int(days_match.group(1))

        # Extract destination — "to [destination]" or "trip to [dest]"
        dest_match = re.search(
            r'(?:to|for|in)\s+([A-Z][a-zA-Z\s]+?)(?:\s+for|\s+on|\s+from|\s+starting|\s+in\s+\w+\s+\d|$)',
            text
        )
        if dest_match:
            trip["destination"] = dest_match.group(1).strip()

        # Extract date
        date_patterns = [
            (r'(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*', 'dm'),
            (r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+(\d{1,2})', 'md'),
            (r'(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})', 'full'),
        ]
        months = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }

        for pattern, fmt in date_patterns:
            match = re.search(pattern, text_lower)
            if match:
                try:
                    if fmt == 'dm':
                        day = int(match.group(1))
                        month = months.get(match.group(2)[:3], 1)
                        year = datetime.now().year
                        dt = datetime(year, month, day)
                        if dt < datetime.now():
                            dt = dt.replace(year=year + 1)
                        trip["start_date"] = dt.strftime("%Y-%m-%d")
                    elif fmt == 'md':
                        month = months.get(match.group(1)[:3], 1)
                        day = int(match.group(2))
                        year = datetime.now().year
                        dt = datetime(year, month, day)
                        if dt < datetime.now():
                            dt = dt.replace(year=year + 1)
                        trip["start_date"] = dt.strftime("%Y-%m-%d")
                except Exception:
                    pass
                break

        # "next week"
        if "next week" in text_lower and not trip["start_date"]:
            next_monday = datetime.now() + timedelta(days=(7 - datetime.now().weekday()))
            trip["start_date"] = next_monday.strftime("%Y-%m-%d")

        return trip

    # ════════════════════════════════════════════════════════
    # STEP 2: WEATHER
    # ════════════════════════════════════════════════════════

    async def _check_weather(self, destination: str) -> tuple:
        """Check weather at destination."""
        weather_tool = self.tools.get_tool("weather") if self.tools else None
        if not weather_tool:
            return "", {}

        try:
            result = weather_tool.get_weather(city=destination)

            if not result or result.get("error"):
                return "", {}

            section = (
                f"🌤️ WEATHER IN {destination.upper()}\n"
                f"{'─' * 35}\n"
                f"{result.get('formatted', 'Weather data unavailable')}"
            )
            return section, result

        except Exception as e:
            logger.warning(f"Weather check skipped: {e}")
            return "", {}
    # ════════════════════════════════════════════════════════
    # STEP 3: CALENDAR CHECK
    # ════════════════════════════════════════════════════════

    async def _check_calendar(
        self, start_date: str, days: int
    ) -> tuple:
        """Check calendar for conflicts during trip dates."""
        calendar_tool = self.tools.get_tool("calendar") if self.tools else None
        if not calendar_tool:
            return "", []

        try:
            # Get events for the trip period
            result = calendar_tool.list_events(days=days + 7)
            events = result.get("events", [])

            if not events:
                return (
                    "📅 CALENDAR CHECK\n"
                    f"{'─' * 35}\n"
                    "  ✅ No conflicts found! Your calendar is clear.",
                    [],
                )

            # Filter events that overlap with trip dates
            conflicts = []
            if start_date:
                try:
                    trip_start = datetime.strptime(start_date, "%Y-%m-%d")
                    trip_end = trip_start + timedelta(days=days)

                    for event in events:
                        event_start_str = event.get("start", "")
                        if not event_start_str:
                            continue
                        try:
                            if "T" in event_start_str:
                                event_start = datetime.fromisoformat(
                                    event_start_str.replace("Z", "+00:00")
                                ).replace(tzinfo=None)
                            else:
                                event_start = datetime.strptime(
                                    event_start_str[:10], "%Y-%m-%d"
                                )
                            if trip_start <= event_start <= trip_end:
                                conflicts.append(event)
                        except Exception:
                            continue
                except Exception:
                    conflicts = events[:5]  # Just show upcoming
            else:
                conflicts = events[:5]

            if not conflicts:
                return (
                    "📅 CALENDAR CHECK\n"
                    f"{'─' * 35}\n"
                    "  ✅ No conflicts during your trip dates!",
                    [],
                )

            lines = [
                f"📅 CALENDAR CONFLICTS ({len(conflicts)} events)\n"
                f"{'─' * 35}"
            ]
            for i, evt in enumerate(conflicts, 1):
                summary = evt.get("summary", "Untitled")
                start = evt.get("start", "")
                if "T" in start:
                    try:
                        dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
                        start_display = dt.strftime("%b %d, %I:%M %p")
                    except Exception:
                        start_display = start[:16]
                else:
                    start_display = start[:10]
                lines.append(f"  ⚠️ {i}. {summary} — {start_display}")

            return "\n".join(lines), conflicts

        except Exception as e:
            logger.error(f"Calendar check error: {e}")
            return "", []

    # ════════════════════════════════════════════════════════
    # STEP 4: FLIGHTS
    # ════════════════════════════════════════════════════════

    async def _search_flights(self, origin: str, destination: str) -> str:
        """Search flights for the trip."""
        flight_tool = self.tools.get_tool("flight") if self.tools else None
        if not flight_tool:
            return ""

        try:
            result = flight_tool.search_flights(
                origin=origin, destination=destination
            )
            formatted = result.get("formatted", "")
            if formatted:
                return (
                    f"✈️ FLIGHTS: {origin.title()} → {destination.title()}\n"
                    f"{'─' * 35}\n"
                    f"{formatted}"
                )
        except Exception as e:
            logger.error(f"Flight search error: {e}")

        return ""

    # ════════════════════════════════════════════════════════
    # STEP 5: HOTELS
    # ════════════════════════════════════════════════════════

    async def _search_hotels(self, destination: str, nights: int) -> str:
        """Search hotels for the trip."""
        hotel_tool = self.tools.get_tool("hotel") if self.tools else None
        if not hotel_tool:
            return ""

        try:
            result = hotel_tool.search_hotels(
                destination=destination,
                nights=nights,
            )
            formatted = result.get("formatted", "")
            if formatted:
                return (
                    f"🏨 HOTELS IN {destination.upper()}\n"
                    f"{'─' * 35}\n"
                    f"{formatted}"
                )
        except Exception as e:
            logger.error(f"Hotel search error: {e}")

        return ""

    # ════════════════════════════════════════════════════════
    # STEP 6: ITINERARY
    # ════════════════════════════════════════════════════════

    async def _create_itinerary(
        self, destination: str, days: int, interests: str
    ) -> str:
        """Create day-by-day itinerary."""
        itinerary_tool = self.tools.get_tool("itinerary") if self.tools else None
        if not itinerary_tool:
            return ""

        try:
            result = itinerary_tool.create_itinerary(
                destination=destination,
                days=days,
                interests=interests,
            )
            formatted = result.get("formatted", "")
            if formatted:
                return formatted
        except Exception as e:
            logger.error(f"Itinerary creation error: {e}")

        return ""

    # ════════════════════════════════════════════════════════
    # STEP 7: SMART TIPS
    # ════════════════════════════════════════════════════════

    def _generate_tips(
        self, destination: str, weather_data: Dict, start_date: str
    ) -> str:
        """Generate practical travel tips based on weather and destination."""
        tips = []

        # Weather-based tips
        if weather_data:
            temp = weather_data.get("temperature") or weather_data.get("temp")
            if isinstance(temp, (int, float)):
                if temp < 5:
                    tips.append("🧥 Pack heavy winter clothing — it's freezing!")
                elif temp < 15:
                    tips.append("🧣 Carry warm layers and a jacket")
                elif temp > 35:
                    tips.append("☀️ Very hot — stay hydrated, wear sunscreen")
                elif temp > 28:
                    tips.append("🌡️ Warm weather — light cotton clothes recommended")

            condition = str(weather_data.get("condition", "")).lower()
            if not condition:
                condition = str(weather_data.get("formatted", "")).lower()

            if any(w in condition for w in ["rain", "drizzle", "shower", "precipitation"]):
                tips.append("🌧️ Rain expected — carry an umbrella and waterproof bag")
            if any(w in condition for w in ["snow", "blizzard"]):
                tips.append("❄️ Snow expected — pack waterproof boots and warm gear")
            if any(w in condition for w in ["fog", "mist", "haze"]):
                tips.append("🌫️ Low visibility expected — drive carefully")
            if any(w in condition for w in ["wind", "gust"]):
                tips.append("💨 Windy conditions — secure loose items")

            humidity = weather_data.get("humidity")
            if isinstance(humidity, (int, float)) and humidity > 80:
                tips.append("💧 High humidity — carry quick-dry clothes")

        # Destination-based tips
        dest_lower = destination.lower()
        hill_stations = [
            "manali", "shimla", "darjeeling", "ooty", "munnar",
            "mussoorie", "nainital", "kodaikanal", "coorg", "leh",
            "ladakh", "srinagar", "gangtok", "shillong",
        ]
        beach_places = [
            "goa", "kerala", "pondicherry", "andaman", "lakshadweep",
            "kovalam", "varkala", "puri", "vizag", "alibaug",
        ]
        metro_cities = [
            "mumbai", "delhi", "bangalore", "bengaluru", "chennai",
            "kolkata", "hyderabad", "pune", "ahmedabad",
        ]

        if any(h in dest_lower for h in hill_stations):
            tips.append("⛰️ Mountain destination — carry altitude sickness medicine")
            tips.append("🔋 Battery drains faster in cold — carry a power bank")
        if any(b in dest_lower for b in beach_places):
            tips.append("🏖️ Beach destination — carry sunscreen SPF 50+")
            tips.append("🩴 Pack flip-flops and beachwear")
        if any(m in dest_lower for m in metro_cities):
            tips.append("🚇 Use metro/public transport to avoid traffic")

        # General tips
        tips.append("📱 Download offline maps for the area")
        tips.append("💳 Carry some cash — not all places accept cards")

        if not tips:
            return ""

        lines = [
            f"💡 SMART TIPS\n"
            f"{'─' * 35}"
        ]
        for tip in tips:
            lines.append(f"  {tip}")

        return "\n".join(lines)

    # ════════════════════════════════════════════════════════
    # CONFLICT RESOLUTION
    # ════════════════════════════════════════════════════════

    async def resolve_conflicts(self, action: str = "reschedule") -> Dict[str, Any]:
        """Handle calendar conflicts — reschedule or cancel."""
        if not self._last_conflicts:
            return {"formatted": "No pending conflicts to resolve."}

        calendar_tool = self.tools.get_tool("calendar") if self.tools else None
        if not calendar_tool:
            return {"formatted": "Calendar not available."}

        results = []
        for event in self._last_conflicts:
            event_id = event.get("id", "")
            summary = event.get("summary", "Untitled")

            if action == "cancel":
                try:
                    result = calendar_tool.delete_event(event_id=event_id)
                    results.append(f"  ❌ Cancelled: {summary}")
                except Exception:
                    results.append(f"  ⚠️ Failed to cancel: {summary}")
            else:
                # Reschedule to after trip
                try:
                    trip_end = datetime.strptime(
                        self._last_trip.get("start_date", ""),
                        "%Y-%m-%d"
                    ) + timedelta(days=self._last_trip.get("days", 3) + 1)
                    results.append(
                        f"  📅 '{summary}' — suggest moving to "
                        f"{trip_end.strftime('%b %d')}"
                    )
                except Exception:
                    results.append(f"  ⚠️ Couldn't reschedule: {summary}")

        self._last_conflicts = []

        formatted = (
            f"📅 Conflict Resolution\n"
            f"{'─' * 35}\n"
            + "\n".join(results)
        )

        return {"success": True, "formatted": formatted}

    # ════════════════════════════════════════════════════════
    # DETECTION
    # ════════════════════════════════════════════════════════

    @staticmethod
    def is_trip_planning_request(user_input: str) -> bool:
        """Detect if user input is a comprehensive trip planning request."""
        text = user_input.lower()

        # Must have destination indicator
        has_destination = any(w in text for w in [
            " to ", " for ", " in ", "visit", "going to",
            "traveling to", "travelling to",
        ])

        # Must have planning intent
        has_planning = any(w in text for w in [
            "plan", "trip", "vacation", "holiday", "tour",
            "travel", "getaway", "want to go", "want to visit",
            "thinking of going", "planning to go",
        ])

        # Must have duration OR date (distinguishes from simple "hotels in Goa")
        has_detail = bool(
            re.search(r'\d+\s*(?:day|night|week)', text) or
            re.search(r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)', text) or
            re.search(r'\d{1,2}(?:st|nd|rd|th)', text) or
            any(w in text for w in [
                "next week", "next month", "this weekend",
                "tomorrow", "starting",
            ])
        )

        return has_destination and has_planning and has_detail