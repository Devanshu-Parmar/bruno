"""
BRUNO — Maps Tool
Directions, distances, traffic estimates, and nearby places.
Uses OpenStreetMap + OSRM (free, no API key).
"""

import re
from datetime import datetime
from typing import Optional, Dict, Any

import httpx

from tools.base_tool import BaseTool


class MapsTool(BaseTool):
    name = "maps"
    description = "Get directions, distances, travel times, traffic estimates, and find nearby places."
    category = "travel"
    requires_internet = True
    actions = {
        "get_directions": "Get directions between two places",
        "get_distance": "Get distance between two places",
        "find_nearby": "Find nearby places (restaurants, gas stations, etc.)",
        "estimate_traffic": "Estimate traffic conditions for a route",
    }

    TRANSPORT_PROFILES = {
        "car": "car",
        "drive": "car",
        "driving": "car",
        "bike": "bike",
        "bicycle": "bike",
        "cycling": "bike",
        "walk": "foot",
        "walking": "foot",
        "foot": "foot",
        "on foot": "foot",
    }

    def _geocode(self, place: str) -> Optional[Dict]:
        """Geocode a place name to coordinates using Nominatim."""
        try:
            resp = httpx.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": place, "format": "json", "limit": 1},
                headers={"User-Agent": "BRUNO-AI-Assistant/1.0"},
                timeout=10,
            )
            data = resp.json()
            if data:
                return {
                    "name": data[0].get("display_name", place),
                    "short_name": place.title(),
                    "lat": float(data[0]["lat"]),
                    "lon": float(data[0]["lon"]),
                }
        except Exception as e:
            self.logger.error(f"Geocode error: {e}")
        return None

    def _parse_route_query(self, query: str) -> Dict[str, str]:
        """Parse natural language route query."""
        query_lower = query.lower().strip()
        origin = ""
        destination = ""
        mode = "car"

        # Extract transport mode
        for keyword, profile in self.TRANSPORT_PROFILES.items():
            if f"by {keyword}" in query_lower or f" {keyword}" == query_lower[-len(keyword)-1:]:
                mode = profile
                query_lower = query_lower.replace(f"by {keyword}", "").strip()
                break

        # Clean common prefixes
        for prefix in [
            "directions ", "direction ", "navigate ", "route ",
            "get directions ", "get distance ", "get route ",
            "show me ", "give me ", "find ",
        ]:
            if query_lower.startswith(prefix):
                query_lower = query_lower[len(prefix):].strip()

        # ─── PATTERN 1: "from X to Y" ───
        match = re.search(r'from\s+(.+?)\s+to\s+(.+?)(?:\s+by\s+\w+)?\s*$', query_lower)
        if match:
            origin = match.group(1).strip()
            destination = match.group(2).strip()

        # ─── PATTERN 2: "how far is X from Y" ───
        if not origin:
            match = re.search(r'how\s+far\s+(?:is\s+)?(.+?)\s+from\s+(.+?)$', query_lower)
            if match:
                # "how far is delhi from mumbai" → origin=mumbai, dest=delhi
                destination = match.group(1).strip()
                origin = match.group(2).strip()

        # ─── PATTERN 3: "distance from X to Y" / "distance between X and Y" ───
        if not origin:
            match = re.search(r'(?:distance|far)\s+(?:from\s+)?(.+?)\s+to\s+(.+?)$', query_lower)
            if match:
                origin = match.group(1).strip()
                destination = match.group(2).strip()

        # ─── PATTERN 4: "distance between X and Y" ───
        if not origin:
            match = re.search(r'between\s+(.+?)\s+and\s+(.+?)$', query_lower)
            if match:
                origin = match.group(1).strip()
                destination = match.group(2).strip()

        # ─── PATTERN 5: "X to Y" (simple) ───
        if not origin:
            parts = re.split(r'\s+to\s+', query_lower)
            if len(parts) == 2:
                origin = parts[0].strip()
                destination = parts[1].strip()

        # ─── PATTERN 6: "traffic X to Y" or "traffic from X to Y" ───
        if not origin:
            match = re.search(r'traffic\s+(?:from\s+)?(.+?)\s+to\s+(.+?)$', query_lower)
            if match:
                origin = match.group(1).strip()
                destination = match.group(2).strip()

        # Clean leftover words from origin
        for prefix in [
            "how far is ", "how far ", "how do i get ",
            "how to get ", "distance ", "traffic ",
        ]:
            if origin.startswith(prefix):
                origin = origin[len(prefix):].strip()

        # Clean trailing filler
        for suffix in [" please", " pls", " thanks", " now", " quickly"]:
            destination = destination.replace(suffix, "").strip()
            origin = origin.replace(suffix, "").strip()

        return {"origin": origin, "destination": destination, "mode": mode}
    def get_directions(
        self,
        origin: str = "",
        destination: str = "",
        mode: str = "car",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Get directions between two places."""
        # Parse from query if needed
        if query and (not origin or not destination):
            parsed = self._parse_route_query(query)
            origin = origin or parsed["origin"]
            destination = destination or parsed["destination"]
            mode = parsed.get("mode", mode)

        if not origin or not destination:
            return {"formatted": "I need both origin and destination. Say: 'directions from [A] to [B]'"}

        origin_geo = self._geocode(origin)
        dest_geo = self._geocode(destination)

        if not origin_geo:
            return {"formatted": f"❌ Could not find location: '{origin}'"}
        if not dest_geo:
            return {"formatted": f"❌ Could not find location: '{destination}'"}

        # Map mode to OSRM profile
        osrm_profile = mode if mode in ("car", "bike", "foot") else "car"

        try:
            coords = f"{origin_geo['lon']},{origin_geo['lat']};{dest_geo['lon']},{dest_geo['lat']}"
            resp = httpx.get(
                f"https://router.project-osrm.org/route/v1/{osrm_profile}/{coords}",
                params={"overview": "false", "steps": "true"},
                timeout=15,
            )
            data = resp.json()

            if data.get("code") == "Ok" and data.get("routes"):
                route = data["routes"][0]
                distance_km = route["distance"] / 1000
                duration_min = route["duration"] / 60

                # Format distance
                if distance_km < 1:
                    dist_str = f"{int(distance_km * 1000)} meters"
                else:
                    dist_str = f"{distance_km:.1f} km"

                # Format duration
                if duration_min < 60:
                    dur_str = f"{int(duration_min)} minutes"
                else:
                    hours = int(duration_min // 60)
                    mins = int(duration_min % 60)
                    dur_str = f"{hours}h {mins}m"

                # Transport emoji
                mode_emoji = {"car": "🚗", "bike": "🚲", "foot": "🚶"}.get(osrm_profile, "🚗")

                # Traffic estimate
                traffic_note = self._get_traffic_note(duration_min, osrm_profile)

                # Turn-by-turn summary
                steps_summary = self._summarize_steps(route.get("legs", []), max_steps=50)

                formatted = (
                    f"{mode_emoji} {origin_geo['short_name']} → {dest_geo['short_name']}\n"
                    f"📏 Distance: {dist_str}\n"
                    f"⏱️ Estimated time: {dur_str} (by {osrm_profile})\n"
                    f"{traffic_note}"
                )

                if steps_summary:
                    formatted += f"\n\n📍 Route:\n{steps_summary}"

                return {
                    "success": True,
                    "origin": origin_geo["short_name"],
                    "destination": dest_geo["short_name"],
                    "distance_km": round(distance_km, 1),
                    "duration_minutes": round(duration_min),
                    "mode": osrm_profile,
                    "formatted": formatted,
                }

        except Exception as e:
            self.logger.error(f"Routing error: {e}")

        return {"formatted": "❌ Could not calculate route. Check the location names and try again."}

    def get_distance(self, origin: str = "", destination: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Get distance between two places (alias for get_directions)."""
        return self.get_directions(origin=origin, destination=destination, query=query, **kwargs)

    def find_nearby(self, query: str = "", place: str = "", category: str = "", **kwargs) -> Dict[str, Any]:
        """Find nearby places using Nominatim search."""
        search_place = place or ""
        search_category = category or ""

        if query and not search_place:
            # Parse "restaurants near Times Square" or "gas stations in Mumbai"
            match = re.search(r'(.+?)\s+(?:near|in|around|close to)\s+(.+)', query, re.IGNORECASE)
            if match:
                search_category = match.group(1).strip()
                search_place = match.group(2).strip()
            else:
                search_category = query

        if not search_place:
            return {"formatted": "Where should I look? Say: 'restaurants near [location]'"}

        search_query = f"{search_category} near {search_place}" if search_category else search_place

        try:
            resp = httpx.get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "q": search_query,
                    "format": "json",
                    "limit": 8,
                    "addressdetails": 1,
                },
                headers={"User-Agent": "BRUNO-AI-Assistant/1.0"},
                timeout=10,
            )
            results = resp.json()

            if not results:
                return {"formatted": f"No results found for '{search_query}'."}

            lines = [f"📍 Results for '{search_category}' near {search_place}:"]
            places = []
            for i, r in enumerate(results, 1):
                name = r.get("display_name", "Unknown")
                # Shorten the display name
                parts = name.split(",")
                short_name = ", ".join(parts[:3]).strip()
                place_type = r.get("type", "").replace("_", " ").title()

                lines.append(f"  {i}. {short_name}")
                if place_type:
                    lines[-1] += f" ({place_type})"

                places.append({
                    "name": short_name,
                    "type": place_type,
                    "lat": r.get("lat"),
                    "lon": r.get("lon"),
                })

            return {
                "success": True,
                "places": places,
                "count": len(places),
                "formatted": "\n".join(lines),
            }

        except Exception as e:
            self.logger.error(f"Nearby search error: {e}")
            return {"formatted": f"❌ Search error: {e}"}

    def estimate_traffic(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Estimate traffic conditions based on time of day."""
        # Get the route first
        result = self.get_directions(query=query, **kwargs)

        if not result.get("success"):
            return result

        base_minutes = result.get("duration_minutes", 0)
        hour = datetime.now().hour

        # Traffic multipliers by time of day
        if 7 <= hour <= 9:
            multiplier = 1.6
            period = "morning rush hour"
            emoji = "🔴"
        elif 17 <= hour <= 19:
            multiplier = 1.7
            period = "evening rush hour"
            emoji = "🔴"
        elif 9 < hour < 12:
            multiplier = 1.2
            period = "mid-morning"
            emoji = "🟡"
        elif 12 <= hour <= 14:
            multiplier = 1.3
            period = "lunch hour"
            emoji = "🟡"
        elif 14 < hour < 17:
            multiplier = 1.15
            period = "afternoon"
            emoji = "🟢"
        elif 19 < hour <= 22:
            multiplier = 1.1
            period = "evening"
            emoji = "🟢"
        else:
            multiplier = 0.9
            period = "night (light traffic)"
            emoji = "🟢"

        adjusted_min = base_minutes * multiplier
        if adjusted_min < 60:
            adj_str = f"{int(adjusted_min)} minutes"
        else:
            hours = int(adjusted_min // 60)
            mins = int(adjusted_min % 60)
            adj_str = f"{hours}h {mins}m"

        formatted = (
            f"{result['formatted']}\n\n"
            f"🚦 Traffic Estimate ({period}):\n"
            f"  {emoji} Current conditions: {period}\n"
            f"  ⏱️ Estimated with traffic: {adj_str}\n"
            f"  📊 Traffic multiplier: {multiplier:.1f}x"
        )

        return {
            "success": True,
            "base_minutes": base_minutes,
            "traffic_minutes": round(adjusted_min),
            "multiplier": multiplier,
            "period": period,
            "formatted": formatted,
        }

    def _get_traffic_note(self, base_minutes: float, mode: str) -> str:
        """Add a brief traffic note based on time of day."""
        if mode != "car":
            return ""

        hour = datetime.now().hour
        if 7 <= hour <= 9 or 17 <= hour <= 19:
            extra = int(base_minutes * 0.6)
            extra_str = self._format_duration(extra)
            return f"🚦 Rush hour — expect +{extra_str} delay"
        elif 12 <= hour <= 14:
            extra = int(base_minutes * 0.3)
            extra_str = self._format_duration(extra)
            return f"🚦 Moderate traffic — possible +{extra_str}"
        return ""

    @staticmethod
    def _format_duration(minutes: int) -> str:
        """Format minutes into human readable string."""
        if minutes < 60:
            return f"{minutes} min"
        hours = minutes // 60
        mins = minutes % 60
        if mins == 0:
            return f"{hours}h"
        return f"{hours}h {mins}m"

    def _summarize_steps(self, legs: list, max_steps: int = 6) -> str:
        """Create a brief turn-by-turn summary."""
        if not legs:
            return ""

        all_steps = []
        for leg in legs:
            for step in leg.get("steps", []):
                maneuver = step.get("maneuver", {})
                instruction = maneuver.get("type", "")
                modifier = maneuver.get("modifier", "")
                name = step.get("name", "")
                distance = step.get("distance", 0)

                if instruction == "depart":
                    all_steps.append(f"  1. Start on {name or 'the road'}")
                elif instruction == "arrive":
                    all_steps.append(f"  {len(all_steps)+1}. Arrive at destination")
                elif instruction == "turn":
                    dist_str = f"{distance/1000:.1f} km" if distance > 1000 else f"{int(distance)} m"
                    direction = modifier.replace("sharp ", "").title() if modifier else ""
                    all_steps.append(f"  {len(all_steps)+1}. Turn {direction} onto {name or 'road'} ({dist_str})")
                elif name:
                    dist_str = f"{distance/1000:.1f} km" if distance > 1000 else f"{int(distance)} m"
                    all_steps.append(f"  {len(all_steps)+1}. Continue on {name} ({dist_str})")

        # Limit steps
        if len(all_steps) > max_steps:
            shown = all_steps[:max_steps-1] + [f"  ... ({len(all_steps) - max_steps + 1} more steps)"] + [all_steps[-1]]
            return "\n".join(shown)

        return "\n".join(all_steps) if all_steps else ""