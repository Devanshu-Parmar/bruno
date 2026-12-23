"""
BRUNO — Weather Tool
Uses Open-Meteo API (100% free, no API key, no signup).
"""

import re
import httpx
from datetime import datetime
from typing import Optional, Dict, Any

from config import settings
from tools.base_tool import BaseTool


# WMO Weather interpretation codes
WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}

# Common words to strip when extracting city names
STRIP_WORDS = [
    "whats", "what's", "what", "is", "the", "how", "hows", "how's",
    "current", "currently", "today", "now", "right now", "weather",
    "temperature", "forecast", "rain", "sunny", "cloudy",
    "check", "get", "show", "tell", "me", "give", "please", "pls",
    "can", "you", "in", "for", "at", "of", "my", "a", "an",
    "yes", "yeah", "yep", "ok", "okay", "sure", "and", "also",
]


class WeatherTool(BaseTool):
    name = "weather"
    description = "Get current weather and forecasts for any city using Open-Meteo (free, no API key)."
    category = "intelligence"
    requires_internet = True
    actions = {
        "get_weather": "Get current weather for a city",
        "get_forecast": "Get multi-day weather forecast",
    }

    def __init__(self):
        super().__init__()
        self._geocode_cache: Dict[str, Dict] = {}

    def _geocode(self, city: str) -> Optional[Dict]:
        """Convert city name to lat/lon using Open-Meteo geocoding."""
        if city.lower() in self._geocode_cache:
            return self._geocode_cache[city.lower()]

        try:
            resp = httpx.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 10, "language": "en"},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()

            results = data.get("results", [])
            if not results:
                return None

            city_lower = city.lower().strip()

            # ── Well-known ambiguous city overrides ──
            # These cities have multiple geocoding results but one is clearly
            # the famous/intended one. Maps city_lower → preferred admin1 region.
            PREFERRED_REGIONS = {
                "manali": "Himachal Pradesh",
                "shimla": "Himachal Pradesh",
                "mussoorie": "Uttarakhand",
                "nainital": "Uttarakhand",
                "darjeeling": "West Bengal",
                "ooty": "Tamil Nadu",  # Ooty IS in Tamil Nadu and is the famous one
                "munnar": "Kerala",
                "kodaikanal": "Tamil Nadu",
                "gangtok": "Sikkim",
                "leh": "Ladakh",
                "srinagar": "Jammu and Kashmir",
                "rishikesh": "Uttarakhand",
                "haridwar": "Uttarakhand",
                "dehradun": "Uttarakhand",
                "dharamshala": "Himachal Pradesh",
                "mcleodganj": "Himachal Pradesh",
                "kasol": "Himachal Pradesh",
                "gulmarg": "Jammu and Kashmir",
                "pahalgam": "Jammu and Kashmir",
                "coorg": "Karnataka",
                "lonavala": "Maharashtra",
                "mahabaleshwar": "Maharashtra",
                "mount abu": "Rajasthan",
                "udaipur": "Rajasthan",
                "jaisalmer": "Rajasthan",
                "varanasi": "Uttar Pradesh",
                "agra": "Uttar Pradesh",
                "amritsar": "Punjab",
                "pondicherry": "Puducherry",
                "puducherry": "Puducherry",
                "alleppey": "Kerala",
                "varkala": "Kerala",
                "hampi": "Karnataka",
                "madurai": "Tamil Nadu",
                "mysore": "Karnataka",
                "mysuru": "Karnataka",
            }

            preferred_region = PREFERRED_REGIONS.get(city_lower)

            # Strategy 1: If we have a preferred region override, use it
            if preferred_region:
                for r in results:
                    r_name = r.get("name", "").lower()
                    r_admin1 = r.get("admin1", "")
                    if r_name == city_lower and r_admin1 == preferred_region:
                        best = r
                        self.logger.debug(
                            f"Geocoded '{city}' → {best['name']}, {r_admin1} (preferred region override)"
                        )
                        location = {
                            "name": best.get("name", city),
                            "country": best.get("country", ""),
                            "lat": best["latitude"],
                            "lon": best["longitude"],
                            "timezone": best.get("timezone", "auto"),
                        }
                        self._geocode_cache[city.lower()] = location
                        return location

            # Strategy 2: Exact name match — prefer by elevation (higher = more
            # likely the famous hill station / mountain destination)
            exact_matches = [
                r for r in results
                if r.get("name", "").lower() == city_lower
            ]

            if len(exact_matches) > 1:
                # Check if any match has significantly higher elevation
                # (mountain towns are usually the famous ones people ask about)
                matches_with_elevation = [
                    r for r in exact_matches
                    if r.get("elevation") is not None
                ]

                if matches_with_elevation:
                    # Sort by elevation descending — pick highest
                    matches_with_elevation.sort(
                        key=lambda r: r.get("elevation", 0), reverse=True
                    )

                    highest = matches_with_elevation[0]
                    lowest = matches_with_elevation[-1]

                    # Only prefer high elevation if there's a significant
                    # difference (>500m), otherwise fall back to population
                    elev_diff = (highest.get("elevation", 0) or 0) - (lowest.get("elevation", 0) or 0)

                    if elev_diff > 500:
                        best = highest
                        self.logger.debug(
                            f"Geocoded '{city}' → {best['name']}, {best.get('admin1', '')} "
                            f"(preferred higher elevation: {best.get('elevation', '?')}m)"
                        )
                        location = {
                            "name": best.get("name", city),
                            "country": best.get("country", ""),
                            "lat": best["latitude"],
                            "lon": best["longitude"],
                            "timezone": best.get("timezone", "auto"),
                        }
                        self._geocode_cache[city.lower()] = location
                        return location

            # Strategy 3: Exact name match in India (user's likely country)
            for r in results:
                if (r.get("name", "").lower() == city_lower and
                        r.get("country_code", "").upper() == "IN"):
                    # If there's only one Indian match, use it
                    indian_matches = [
                        x for x in results
                        if x.get("name", "").lower() == city_lower
                        and x.get("country_code", "").upper() == "IN"
                    ]
                    if len(indian_matches) == 1:
                        best = indian_matches[0]
                        break
                    # Multiple Indian matches — prefer by population
                    best = max(indian_matches, key=lambda x: x.get("population", 0) or 0)
                    break
            else:
                # Strategy 4: Any exact name match
                best = None
                for r in results:
                    if r.get("name", "").lower() == city_lower:
                        best = r
                        break

                # Strategy 5: Fallback to first result
                if not best:
                    best = results[0]

            location = {
                "name": best.get("name", city),
                "country": best.get("country", ""),
                "lat": best["latitude"],
                "lon": best["longitude"],
                "timezone": best.get("timezone", "auto"),
            }
            self._geocode_cache[city.lower()] = location
            self.logger.debug(
                f"Geocoded '{city}' → {location['name']}, {location['country']}"
            )
            return location
        except Exception as e:
            self.logger.error(f"Geocoding error: {e}")

        return None

    def get_weather(
        self,
        city: Optional[str] = None,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Get current weather for a location.

        Args:
            city: City name (e.g., "Mumbai", "New York")
            lat/lon: Direct coordinates (override city)
        """
        # Parse city from query if not provided
        query = kwargs.get("query", "")
        if not city and query:
            city = self._extract_city(query)
        if not city:
            city = settings.weather.default_city

        self.logger.info(f"Getting weather for city: {city}")

        # Geocode
        if lat is None or lon is None:
            location = self._geocode(city)
            if not location:
                return {"error": f"Could not find city: {city}"}
            lat, lon = location["lat"], location["lon"]
            city = location["name"]
            country = location.get("country", "")
        else:
            country = ""

        try:
            resp = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation",
                    "timezone": "auto",
                },
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            current = data.get("current", {})

            weather_code = current.get("weather_code", 0)
            result = {
                "city": city,
                "country": country,
                "temperature": current.get("temperature_2m"),
                "feels_like": current.get("apparent_temperature"),
                "humidity": current.get("relative_humidity_2m"),
                "wind_speed": current.get("wind_speed_10m"),
                "precipitation": current.get("precipitation"),
                "condition": WMO_CODES.get(weather_code, "Unknown"),
                "weather_code": weather_code,
                "units": {
                    "temperature": "°C",
                    "wind_speed": "km/h",
                    "precipitation": "mm",
                },
                "formatted": (
                    f"Weather in {city}"
                    f"{', ' + country if country else ''}: "
                    f"{current.get('temperature_2m')}°C"
                    f" ({WMO_CODES.get(weather_code, 'Unknown')}). "
                    f"Feels like {current.get('apparent_temperature')}°C. "
                    f"Humidity: {current.get('relative_humidity_2m')}%. "
                    f"Wind: {current.get('wind_speed_10m')} km/h."
                ),
            }

            self.logger.info(f"Weather for {city}: {result['temperature']}°C")
            return result

        except Exception as e:
            self.logger.error(f"Weather API error: {e}")
            return {"error": str(e)}

    def get_forecast(
        self,
        city: Optional[str] = None,
        days: int = 5,
        **kwargs,
    ) -> Dict[str, Any]:
        """Get multi-day weather forecast."""
        query = kwargs.get("query", "")
        if not city and query:
            city = self._extract_city(query)
        if not city:
            city = settings.weather.default_city

        self.logger.info(f"Getting forecast for city: {city}")

        location = self._geocode(city)
        if not location:
            return {"error": f"Could not find city: {city}"}

        try:
            resp = httpx.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": location["lat"],
                    "longitude": location["lon"],
                    "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_sum",
                    "timezone": "auto",
                    "forecast_days": min(days, 16),
                },
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            daily = data.get("daily", {})

            forecast_days = []
            dates = daily.get("time", [])
            for i, date in enumerate(dates):
                forecast_days.append({
                    "date": date,
                    "max_temp": daily["temperature_2m_max"][i],
                    "min_temp": daily["temperature_2m_min"][i],
                    "condition": WMO_CODES.get(daily["weather_code"][i], "Unknown"),
                    "precipitation": daily["precipitation_sum"][i],
                })

            # Build summary
            summary_parts = [f"{days}-day forecast for {location['name']}:"]
            for d in forecast_days[:days]:
                dt = datetime.strptime(d["date"], "%Y-%m-%d")
                day_name = dt.strftime("%A")
                summary_parts.append(
                    f"  {day_name}: {d['min_temp']}–{d['max_temp']}°C, {d['condition']}"
                )

            return {
                "city": location["name"],
                "forecast": forecast_days[:days],
                "formatted": "\n".join(summary_parts),
            }

        except Exception as e:
            self.logger.error(f"Forecast error: {e}")
            return {"error": str(e)}

    def _extract_city(self, query: str) -> Optional[str]:
        """Extract city name from a natural language query."""
        if not query:
            return None

        query_clean = query.strip().rstrip("?!.,")
        query_lower = query_clean.lower()

        # ─── MOST RELIABLE: look for "in/for/at/of CITY" anywhere ───
        # This catches "tell me weathe in surat", "weather in mumbai", etc.
        for prep in [" in ", " for ", " at ", " of "]:
            if prep in query_lower:
                # Take everything after the LAST occurrence of the preposition
                after = query_clean.split(prep)[-1].strip()
                # Remove trailing noise words
                for suffix in ["today", "now", "currently", "right now",
                               "tomorrow", "this week", "please", "pls",
                               "too", "also", "as well"]:
                    after = re.sub(rf'\b{suffix}\b', '', after, flags=re.IGNORECASE).strip()
                if after and len(after) > 1:
                    return after.title()

        # ─── "CITY weather" pattern ───
        weather_match = re.search(r'(.+?)\s+weathe', query_lower)
        if weather_match:
            before = weather_match.group(1).strip()
            words = before.split()
            city_words = [w for w in words if w not in STRIP_WORDS]
            if city_words:
                return " ".join(city_words).strip().title()

        # ─── "weather CITY" pattern ───
        weather_after = re.search(r'weathe\w*\s+(.+)', query_lower)
        if weather_after:
            after = weather_after.group(1).strip()
            words = after.split()
            city_words = [w for w in words if w not in STRIP_WORDS]
            if city_words:
                return " ".join(city_words).strip().title()

        # ─── Last resort: strip common words ───
        words = query_lower.split()
        city_words = [w for w in words if w not in STRIP_WORDS and len(w) > 1]
        if city_words:
            return " ".join(city_words).strip().title()

        return None