"""
BRUNO — Flight Tool (v2)
Primary:   AirLabs API         (1,000 free calls/month — airlabs.co)
Secondary: AviationStack API   (100 free calls/month  — aviationstack.com)
Fallback:  OpenSky /states/all (no key, position-only, unreliable but free)

Set these in your .env / config:
    AIRLABS_API_KEY=your_key_here
    AVIATIONSTACK_API_KEY=your_key_here
"""

import os
import re
import math
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, Tuple

import httpx

from tools.base_tool import BaseTool


class FlightTool(BaseTool):
    name = "flight"
    description = "Track flights, check flight status, and get flight information."
    category = "travel"
    requires_internet = True
    actions = {
        "track_flight": "Track a flight by flight number",
        "search_flights": "Search flights between cities",
        "flight_status": "Check status of a specific flight",
    }

    # ── API keys (read from env; set to "" to skip that source) ──
    AIRLABS_KEY = os.getenv("AIRLABS_API_KEY", "")
    AVIATIONSTACK_KEY = os.getenv("AVIATIONSTACK_API_KEY", "")

    AIRLINE_CODES = {
        "ai": "Air India", "6e": "IndiGo", "sg": "SpiceJet",
        "uk": "Vistara", "ix": "Air India Express", "g8": "Go First",
        "i5": "AirAsia India", "qp": "Akasa Air",
        "aa": "American Airlines", "ua": "United Airlines",
        "dl": "Delta Air Lines", "ba": "British Airways",
        "ek": "Emirates", "qr": "Qatar Airways", "sq": "Singapore Airlines",
        "lh": "Lufthansa", "af": "Air France", "ey": "Etihad Airways",
        "tk": "Turkish Airlines", "qf": "Qantas", "ac": "Air Canada",
        "nh": "ANA", "jl": "Japan Airlines", "cx": "Cathay Pacific",
        "fr": "Ryanair", "wn": "Southwest Airlines", "as": "Alaska Airlines",
        "b6": "JetBlue", "ws": "WestJet", "ly": "El Al",
        "et": "Ethiopian Airlines", "ms": "EgyptAir",
        "wy": "Oman Air", "sv": "Saudia",
        "pk": "Pakistan International Airlines",
        "tg": "Thai Airways", "mh": "Malaysia Airlines",
        "pr": "Philippine Airlines", "vn": "Vietnam Airlines",
        "su": "Aeroflot", "w6": "Wizz Air",
        "indigo": "IndiGo",
    }

    IATA_TO_ICAO = {
        "ai": "AIC", "6e": "IGO", "sg": "SEJ", "uk": "VTI",
        "ix": "AXB", "g8": "GOW", "i5": "IAD", "qp": "AKJ",
        "aa": "AAL", "ua": "UAL", "dl": "DAL", "ba": "BAW",
        "ek": "UAE", "qr": "QTR", "sq": "SIA", "lh": "DLH",
        "af": "AFR", "ey": "ETD", "tk": "THY", "qf": "QFA",
        "ac": "ACA", "nh": "ANA", "jl": "JAL", "cx": "CPA",
        "fr": "RYR", "wn": "SWA", "as": "ASA", "b6": "JBU",
        "ws": "WJA", "ly": "ELY", "et": "ETH", "ms": "MSR",
        "wy": "OMA", "sv": "SVA", "pk": "PIA", "tg": "THA",
        "mh": "MAS", "pr": "PAL", "vn": "HVN", "su": "AFL", "w6": "WZZ",
    }
    ICAO_TO_IATA = {v: k for k, v in IATA_TO_ICAO.items()}

    MAJOR_AIRPORTS = {
        "BOM": (19.0896, 72.8656, "Mumbai (BOM)"),
        "DEL": (28.5562, 77.1000, "Delhi (DEL)"),
        "BLR": (13.1986, 77.7066, "Bengaluru (BLR)"),
        "MAA": (12.9941, 80.1709, "Chennai (MAA)"),
        "CCU": (22.6547, 88.4467, "Kolkata (CCU)"),
        "HYD": (17.2403, 78.4294, "Hyderabad (HYD)"),
        "GOI": (15.3808, 73.8314, "Goa (GOI)"),
        "COK": (10.1520, 76.4019, "Kochi (COK)"),
        "PNQ": (18.5822, 73.9197, "Pune (PNQ)"),
        "AMD": (23.0772, 72.6347, "Ahmedabad (AMD)"),
        "JAI": (26.8242, 75.8122, "Jaipur (JAI)"),
        "LKO": (26.7606, 80.8893, "Lucknow (LKO)"),
        "VNS": (25.4524, 82.8593, "Varanasi (VNS)"),
        "DXB": (25.2532, 55.3657, "Dubai (DXB)"),
        "SIN": (1.3644, 103.9915, "Singapore (SIN)"),
        "LHR": (51.4700, -0.4543, "London Heathrow (LHR)"),
        "JFK": (40.6413, -73.7781, "New York JFK (JFK)"),
        "LAX": (33.9425, -118.4081, "Los Angeles (LAX)"),
        "CDG": (49.0097, 2.5479, "Paris CDG (CDG)"),
        "FRA": (50.0379, 8.5622, "Frankfurt (FRA)"),
        "HKG": (22.3080, 113.9185, "Hong Kong (HKG)"),
        "BKK": (13.6900, 100.7501, "Bangkok (BKK)"),
        "NRT": (35.7647, 140.3864, "Tokyo Narita (NRT)"),
        "ICN": (37.4602, 126.4407, "Seoul Incheon (ICN)"),
        "SYD": (-33.9461, 151.1772, "Sydney (SYD)"),
        "DOH": (25.2731, 51.6081, "Doha (DOH)"),
        "AUH": (24.4330, 54.6511, "Abu Dhabi (AUH)"),
        "KUL": (2.7456, 101.7099, "Kuala Lumpur (KUL)"),
        "MCT": (23.5932, 58.2844, "Muscat (MCT)"),
        "IST": (41.2608, 28.7418, "Istanbul (IST)"),
        "MXP": (45.6306, 8.7231, "Milan Malpensa (MXP)"),
        "FCO": (41.8003, 12.2389, "Rome Fiumicino (FCO)"),
        "BCN": (41.2974, 2.0833, "Barcelona (BCN)"),
        "AMS": (52.3086, 4.7639, "Amsterdam (AMS)"),
        "ZRH": (47.4582, 8.5555, "Zurich (ZRH)"),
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

    # ─────────────────────────────────────────────────────────────
    # Public actions
    # ─────────────────────────────────────────────────────────────

    def track_flight(self, flight_number: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        flight = self._extract_flight_number(flight_number or query)
        if not flight:
            return {
                "formatted": (
                    "Please provide a flight number. Examples:\n"
                    "  - 'track flight AI101'\n"
                    "  - 'flight status 6E 826'\n"
                    "  - 'where is EK202'"
                )
            }

        # Source cascade: AirLabs → AviationStack → OpenSky
        result = None

        if self.AIRLABS_KEY:
            result = self._check_airlabs(flight)
            if result:
                self.logger.info(f"Flight {flight}: data from AirLabs")

        if not result and self.AVIATIONSTACK_KEY:
            result = self._check_aviationstack(flight)
            if result:
                self.logger.info(f"Flight {flight}: data from AviationStack")

        if not result:
            self.logger.info(f"Flight {flight}: trying OpenSky fallback")
            result = self._check_opensky(flight)
            if result:
                self.logger.info(f"Flight {flight}: data from OpenSky")

        if result:
            return result

        return self._not_found_response(flight)

    def flight_status(self, flight_number: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        return self.track_flight(flight_number=flight_number, query=query, **kwargs)

    def search_flights(self, origin: str = "", destination: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        if query and (not origin or not destination):
            origin, destination = self._parse_flight_search(query)
        if not origin or not destination:
            return {
                "formatted": (
                    "I need both cities. Examples:\n"
                    "  - 'flights from Mumbai to Delhi'\n"
                    "  - 'flights between London and New York'"
                )
            }
        return self._flight_search_response(origin, destination)

    # ─────────────────────────────────────────────────────────────
    # SOURCE 1: AirLabs  (best free option — 1,000/month)
    # Docs: https://airlabs.co/docs/flight
    # ─────────────────────────────────────────────────────────────

    def _check_airlabs(self, flight_number: str) -> Optional[Dict[str, Any]]:
        """
        Uses /v9/flight endpoint — single flight lookup by IATA flight_iata param.
        Returns clean structured data including lat/lon, status, dep/arr airports.
        """
        clean = self._normalize_flight(flight_number)
        if not clean:
            return None

        try:
            resp = httpx.get(
                "https://airlabs.co/api/v9/flight",
                params={"flight_iata": clean, "api_key": self.AIRLABS_KEY},
                timeout=15,
            )

            if resp.status_code == 401:
                self.logger.warning("AirLabs: invalid API key")
                return None
            if resp.status_code == 429:
                self.logger.warning("AirLabs: rate limit hit")
                return None
            if resp.status_code != 200:
                self.logger.warning(f"AirLabs HTTP {resp.status_code}")
                return None

            body = resp.json()

            # AirLabs returns {"response": {...}} for single flight
            flight_data = body.get("response")
            if not flight_data:
                # Sometimes returns a list — take first match
                resp_list = body.get("response", [])
                if isinstance(resp_list, list) and resp_list:
                    flight_data = resp_list[0]

            if not flight_data:
                self.logger.info(f"AirLabs: no data for {clean}")
                return None

            return self._format_airlabs(flight_data, flight_number)

        except httpx.TimeoutException:
            self.logger.warning("AirLabs: timeout")
        except Exception as e:
            self.logger.error(f"AirLabs error: {e}")

        return None

    def _format_airlabs(self, d: dict, original_input: str) -> Dict[str, Any]:
        flight_iata = d.get("flight_iata", original_input).upper()
        flight_icao = d.get("flight_icao", "")
        airline_iata = (d.get("airline_iata") or "").lower()
        airline_name = self.AIRLINE_CODES.get(airline_iata, d.get("airline_icao", "Unknown"))

        status = d.get("status", "unknown")          # "en-route", "landed", "scheduled", "cancelled"
        lat = d.get("lat")
        lon = d.get("lng")
        alt_m = d.get("alt")                          # metres
        speed_kmh = d.get("speed")                    # km/h
        heading = d.get("dir")
        v_speed = d.get("v_speed")                    # m/s vertical

        dep_iata = d.get("dep_iata", "")
        arr_iata = d.get("arr_iata", "")
        dep_name = self._airport_code_to_name(dep_iata)
        arr_name = self._airport_code_to_name(arr_iata)

        dep_time = d.get("dep_time") or d.get("dep_time_utc", "")
        arr_time = d.get("arr_time") or d.get("arr_time_utc", "")
        dep_actual = d.get("dep_actual") or d.get("dep_actual_utc", "")
        arr_actual = d.get("arr_actual") or d.get("arr_actual_utc", "")
        dep_delayed = d.get("dep_delayed", 0) or 0
        arr_delayed = d.get("arr_delayed", 0) or 0

        updated_ts = d.get("updated")

        # ── Phase / emoji ──
        status_map = {
            "en-route": ("In Flight", "✈️"),
            "landed": ("Landed", "🛬"),
            "scheduled": ("Scheduled", "🕐"),
            "cancelled": ("Cancelled", "❌"),
            "diverted": ("Diverted", "⚠️"),
        }
        phase, phase_emoji = status_map.get(status.lower(), (status.title(), "✈️"))

        if lat is not None and v_speed is not None:
            if v_speed > 2:
                phase, phase_emoji = "Climbing", "🛫"
            elif v_speed < -2:
                phase, phase_emoji = "Descending", "🔽"

        # ── Build formatted string ──
        lines = [f"{phase_emoji} Flight {flight_iata} — {phase}"]
        lines.append(f"  ✈️ Airline: {airline_name}")

        if dep_name:
            dep_str = f"  🛫 Departure: {dep_name}"
            if dep_time:
                dep_str += f"  (sched {dep_time} UTC)"
            if dep_actual:
                dep_str += f"  [actual {dep_actual} UTC]"
            if dep_delayed and int(dep_delayed) > 0:
                dep_str += f"  ⚠️ +{dep_delayed}min late"
            lines.append(dep_str)

        if arr_name:
            arr_str = f"  🛬 Arrival: {arr_name}"
            if arr_time:
                arr_str += f"  (sched {arr_time} UTC)"
            if arr_actual:
                arr_str += f"  [actual {arr_actual} UTC]"
            if arr_delayed and int(arr_delayed) > 0:
                arr_str += f"  ⚠️ +{arr_delayed}min late"
            lines.append(arr_str)

        if lat is not None and lon is not None:
            lines.append(f"  📐 Position: {lat:.4f}°, {lon:.4f}°")
            nearest = self._find_nearest_airport(lat, lon)
            if nearest:
                lines.append(f"  📍 Near: {nearest[0]} ({nearest[1]:.0f} km)")

        if alt_m is not None:
            alt_ft = int(alt_m * 3.28084)
            lines.append(f"  🔼 Altitude: {alt_ft:,} ft ({int(alt_m):,} m)")

        if speed_kmh:
            knots = int(speed_kmh / 1.852)
            lines.append(f"  💨 Speed: {int(speed_kmh)} km/h ({knots} kts)")

        if heading is not None:
            lines.append(f"  🧭 Heading: {self._heading_to_direction(heading)} ({int(heading)}°)")

        if v_speed and abs(v_speed) > 0.5:
            vrate_ftmin = int(v_speed * 196.85)
            arrow = "↑" if v_speed > 0 else "↓"
            lines.append(f"  {arrow} Vertical: {vrate_ftmin:+,} ft/min")

        if updated_ts:
            age_sec = int(datetime.now(timezone.utc).timestamp() - updated_ts)
            if age_sec < 60:
                lines.append(f"  🕐 Updated: {age_sec}s ago")
            elif age_sec < 3600:
                lines.append(f"  🕐 Updated: {age_sec // 60}m ago")

        lines.append(f"\n  🔗 Live tracking:")
        lines.append(f"     flightradar24.com/flight/{flight_iata}")
        lines.append(f"     flightaware.com/live/flight/{flight_iata}")

        return {
            "success": True,
            "live": status.lower() == "en-route",
            "source": "airlabs",
            "flight": flight_iata,
            "callsign": flight_icao,
            "status": phase,
            "airline": airline_name,
            "latitude": lat,
            "longitude": lon,
            "altitude_ft": int(alt_m * 3.28084) if alt_m else None,
            "speed_kmh": int(speed_kmh) if speed_kmh else None,
            "heading": heading,
            "dep_airport": dep_iata,
            "arr_airport": arr_iata,
            "formatted": "\n".join(lines),
        }

    # ─────────────────────────────────────────────────────────────
    # SOURCE 2: AviationStack  (100 free calls/month)
    # Docs: https://aviationstack.com/documentation
    # NOTE: free tier = HTTP only (not HTTPS). We handle that.
    # ─────────────────────────────────────────────────────────────

    def _check_aviationstack(self, flight_number: str) -> Optional[Dict[str, Any]]:
        clean = self._normalize_flight(flight_number)
        if not clean:
            return None

        try:
            # Free tier requires HTTP (not HTTPS)
            resp = httpx.get(
                "http://api.aviationstack.com/v1/flights",
                params={
                    "access_key": self.AVIATIONSTACK_KEY,
                    "flight_iata": clean,
                    "limit": 1,
                },
                timeout=15,
            )

            if resp.status_code != 200:
                self.logger.warning(f"AviationStack HTTP {resp.status_code}")
                return None

            body = resp.json()
            data_list = body.get("data", [])
            if not data_list:
                self.logger.info(f"AviationStack: no data for {clean}")
                return None

            return self._format_aviationstack(data_list[0], flight_number)

        except httpx.TimeoutException:
            self.logger.warning("AviationStack: timeout")
        except Exception as e:
            self.logger.error(f"AviationStack error: {e}")

        return None

    def _format_aviationstack(self, d: dict, original_input: str) -> Dict[str, Any]:
        fl = d.get("flight", {})
        flight_iata = (fl.get("iata") or original_input).upper()
        flight_icao = fl.get("icao", "")

        airline = d.get("airline", {})
        airline_name = airline.get("name", "Unknown")

        dep = d.get("departure", {})
        arr = d.get("arrival", {})
        dep_iata = dep.get("iata", "")
        arr_iata = arr.get("iata", "")
        dep_name = dep.get("airport") or self._airport_code_to_name(dep_iata)
        arr_name = arr.get("airport") or self._airport_code_to_name(arr_iata)

        dep_sched = dep.get("scheduled", "")
        dep_actual = dep.get("actual", "")
        arr_sched = arr.get("scheduled", "")
        arr_actual = arr.get("actual", "")
        dep_delay = dep.get("delay", 0) or 0
        arr_delay = arr.get("delay", 0) or 0

        flight_status = d.get("flight_status", "unknown")
        live = d.get("live", {}) or {}
        lat = live.get("latitude")
        lon = live.get("longitude")
        alt_m = live.get("altitude")
        speed_kmh = live.get("speed_horizontal")
        v_speed = live.get("speed_vertical")
        heading = live.get("direction")
        is_ground = live.get("is_ground", False)

        # Phase
        if flight_status == "active":
            if v_speed and v_speed > 2:
                phase, phase_emoji = "Climbing", "🛫"
            elif v_speed and v_speed < -2:
                phase, phase_emoji = "Descending", "🔽"
            elif is_ground:
                phase, phase_emoji = "On Ground", "🛬"
            else:
                phase, phase_emoji = "In Flight", "✈️"
        elif flight_status == "landed":
            phase, phase_emoji = "Landed", "🛬"
        elif flight_status == "scheduled":
            phase, phase_emoji = "Scheduled", "🕐"
        elif flight_status == "cancelled":
            phase, phase_emoji = "Cancelled", "❌"
        else:
            phase, phase_emoji = flight_status.title(), "✈️"

        lines = [f"{phase_emoji} Flight {flight_iata} — {phase}"]
        lines.append(f"  ✈️ Airline: {airline_name}")

        if dep_name:
            dep_str = f"  🛫 Departure: {dep_name}"
            if dep_sched:
                dep_str += f"  (sched {self._fmt_time(dep_sched)})"
            if dep_actual:
                dep_str += f"  [actual {self._fmt_time(dep_actual)}]"
            if dep_delay and int(dep_delay) > 0:
                dep_str += f"  ⚠️ +{dep_delay}min late"
            lines.append(dep_str)

        if arr_name:
            arr_str = f"  🛬 Arrival: {arr_name}"
            if arr_sched:
                arr_str += f"  (sched {self._fmt_time(arr_sched)})"
            if arr_actual:
                arr_str += f"  [actual {self._fmt_time(arr_actual)}]"
            if arr_delay and int(arr_delay) > 0:
                arr_str += f"  ⚠️ +{arr_delay}min late"
            lines.append(arr_str)

        if lat is not None and lon is not None:
            lines.append(f"  📐 Position: {lat:.4f}°, {lon:.4f}°")
            nearest = self._find_nearest_airport(lat, lon)
            if nearest:
                lines.append(f"  📍 Near: {nearest[0]} ({nearest[1]:.0f} km)")

        if alt_m:
            alt_ft = int(alt_m * 3.28084)
            lines.append(f"  🔼 Altitude: {alt_ft:,} ft ({int(alt_m):,} m)")

        if speed_kmh:
            knots = int(speed_kmh / 1.852)
            lines.append(f"  💨 Speed: {int(speed_kmh)} km/h ({knots} kts)")

        if heading is not None:
            lines.append(f"  🧭 Heading: {self._heading_to_direction(heading)} ({int(heading)}°)")

        lines.append(f"\n  🔗 Live tracking:")
        lines.append(f"     flightradar24.com/flight/{flight_iata}")
        lines.append(f"     flightaware.com/live/flight/{flight_iata}")

        return {
            "success": True,
            "live": flight_status == "active",
            "source": "aviationstack",
            "flight": flight_iata,
            "callsign": flight_icao,
            "status": phase,
            "airline": airline_name,
            "latitude": lat,
            "longitude": lon,
            "altitude_ft": int(alt_m * 3.28084) if alt_m else None,
            "speed_kmh": int(speed_kmh) if speed_kmh else None,
            "heading": heading,
            "dep_airport": dep_iata,
            "arr_airport": arr_iata,
            "formatted": "\n".join(lines),
        }

    # ─────────────────────────────────────────────────────────────
    # SOURCE 3: OpenSky fallback  (position-only, no key needed)
    # Much lighter query — we filter by callsign prefix, not dump all states
    # ─────────────────────────────────────────────────────────────

    def _check_opensky(self, flight_number: str) -> Optional[Dict[str, Any]]:
        clean = flight_number.upper().replace(" ", "").replace("-", "")
        match = re.match(r'^([A-Z]{2,3})(\d+)$', clean)
        if not match:
            return None

        code, num = match.group(1), match.group(2)
        if len(code) == 3:
            icao_prefix = code
            iata_code = self.ICAO_TO_IATA.get(code)
        else:
            iata_code = code.lower()
            icao_prefix = self.IATA_TO_ICAO.get(iata_code, code)

        airline_name = self.AIRLINE_CODES.get(iata_code or "", "Unknown")

        callsigns = []
        callsigns.append(f"{icao_prefix}{num}")
        if num.lstrip("0") != num:
            callsigns.append(f"{icao_prefix}{num.lstrip('0')}")
        if len(num) < 4:
            callsigns.append(f"{icao_prefix}{num.zfill(4)}")
        callsigns = list(dict.fromkeys(callsigns))

        self.logger.info(f"OpenSky fallback: trying {callsigns}")

        try:
            resp = httpx.get(
                "https://opensky-network.org/api/states/all",
                timeout=30,
            )
            if resp.status_code != 200:
                self.logger.warning(f"OpenSky HTTP {resp.status_code}")
                return None

            states = resp.json().get("states") or []
            if not states:
                return None

            for target in callsigns:
                for state in states:
                    if not state or not state[1]:
                        continue
                    if state[1].strip().upper() == target:
                        return self._format_opensky_state(state, flight_number, iata_code, airline_name, target)

            # Fuzzy: same prefix, same number stripped of leading zeros
            for state in states:
                if not state or not state[1]:
                    continue
                cs = state[1].strip().upper()
                if cs.startswith(icao_prefix):
                    cs_num = cs[len(icao_prefix):]
                    if cs_num.lstrip("0") == num.lstrip("0"):
                        return self._format_opensky_state(state, flight_number, iata_code, airline_name, cs)

        except Exception as e:
            self.logger.error(f"OpenSky fallback error: {e}")

        return None

    def _format_opensky_state(self, state, flight_number, iata_code, airline_name, callsign) -> Dict[str, Any]:
        lat, lon = state[6], state[5]
        if lat is None or lon is None:
            return None

        baro_alt = state[7]
        geo_alt = state[13]
        velocity = state[9]
        heading = state[10]
        vertical_rate = state[11]
        on_ground = state[8]
        last_contact = state[4]

        altitude = geo_alt if geo_alt is not None else baro_alt
        alt_ft = int(altitude * 3.28084) if altitude else 0
        alt_m = int(altitude) if altitude else 0
        speed_kmh = int(velocity * 3.6) if velocity else 0
        knots = int(velocity * 1.94384) if velocity else 0
        vrate_ftmin = int(vertical_rate * 196.85) if vertical_rate else 0

        if on_ground:
            phase, phase_emoji = "On Ground", "🛬"
        elif vertical_rate and vertical_rate > 2:
            phase, phase_emoji = "Climbing", "🛫"
        elif vertical_rate and vertical_rate < -2:
            phase, phase_emoji = "Descending", "🔽"
        else:
            phase, phase_emoji = "In Cruise", "✈️"

        location = self._reverse_geocode(lat, lon)
        nearest = self._find_nearest_airport(lat, lon)

        lines = [f"{phase_emoji} Flight {flight_number.upper()} ({callsign}) — {phase}"]
        lines.append(f"  ✈️ Airline: {airline_name}")
        lines.append(f"  ⚠️ Source: OpenSky fallback (limited data)")
        if location:
            lines.append(f"  🌍 Location: {location}")
        lines.append(f"  📐 Position: {lat:.4f}°, {lon:.4f}°")
        if nearest:
            lines.append(f"  📍 Near: {nearest[0]} ({nearest[1]:.0f} km)")
        if not on_ground:
            lines.append(f"  🔼 Altitude: {alt_ft:,} ft ({alt_m:,} m)")
            lines.append(f"  💨 Speed: {speed_kmh} km/h ({knots} kts)")
        if heading is not None:
            lines.append(f"  🧭 Heading: {self._heading_to_direction(heading)} ({int(heading)}°)")
        if vertical_rate and abs(vertical_rate) > 0.5 and not on_ground:
            arrow = "↑" if vertical_rate > 0 else "↓"
            lines.append(f"  {arrow} Vertical: {vrate_ftmin:+,} ft/min")
        if last_contact:
            age = int(datetime.now(timezone.utc).timestamp() - last_contact)
            lines.append(f"  🕐 Updated: {age}s ago" if age < 60 else f"  🕐 Updated: {age // 60}m ago")

        lines.append(f"\n  🔗 Live tracking:")
        lines.append(f"     flightradar24.com/flight/{flight_number.upper()}")
        lines.append(f"     flightaware.com/live/flight/{callsign}")

        return {
            "success": True, "live": True, "source": "opensky",
            "flight": flight_number.upper(), "callsign": callsign,
            "status": phase, "airline": airline_name,
            "latitude": lat, "longitude": lon,
            "altitude_ft": alt_ft, "speed_kmh": speed_kmh,
            "formatted": "\n".join(lines),
        }

    # ─────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────

    def _normalize_flight(self, flight_number: str) -> str:
        """Return uppercase compact IATA flight number, e.g. AI2699, 6E826"""
        clean = flight_number.upper().replace(" ", "").replace("-", "")
        match = re.match(r'^([A-Z0-9]{2,3})(\d{1,4})$', clean)
        if match:
            return match.group(1) + match.group(2)
        return ""

    def _extract_flight_number(self, text: str) -> str:
        text = text.strip()
        for prefix in [
            "track flight", "flight status", "status of flight",
            "where is flight", "check flight", "find flight",
            "track", "status of", "where is", "check", "find", "flight",
        ]:
            if text.lower().startswith(prefix):
                text = text[len(prefix):].strip()

        match = re.search(r'([A-Za-z0-9]{2,3})\s*[-]?\s*(\d{1,4})', text)
        if match:
            return f"{match.group(1).upper()}{match.group(2)}"
        return ""

    def _not_found_response(self, flight_number: str) -> Dict[str, Any]:
        airline_code = flight_number[:2].lower() if len(flight_number) > 2 else ""
        airline = self.AIRLINE_CODES.get(airline_code, "Unknown airline")
        keys_configured = bool(self.AIRLABS_KEY or self.AVIATIONSTACK_KEY)

        if not keys_configured:
            notice = (
                "  ℹ️ For better results, add free API keys to your .env:\n"
                "     AIRLABS_API_KEY=...    (airlabs.co — 1,000 calls/month)\n"
                "     AVIATIONSTACK_API_KEY= (aviationstack.com — 100/month)"
            )
        else:
            notice = (
                "  The flight may not be currently airborne, or data\n"
                "  is temporarily unavailable from all sources."
            )

        formatted = (
            f"✈️ Flight {flight_number.upper()}\n"
            f"  Airline: {airline}\n\n"
            f"  ⚠️ No live data found.\n"
            f"{notice}\n\n"
            f"  🔗 Check here for real-time status:\n"
            f"     flightradar24.com/flight/{flight_number.upper()}\n"
            f"     flightaware.com/live/flight/{flight_number.upper()}\n"
            f"     google.com/search?q=flight+{flight_number.upper()}+status"
        )
        return {"success": True, "live": False, "flight": flight_number.upper(),
                "airline": airline, "formatted": formatted}

    def _airport_code_to_name(self, code: Optional[str]) -> Optional[str]:
        if not code:
            return None
        code = code.upper()
        if code in self.MAJOR_AIRPORTS:
            return self.MAJOR_AIRPORTS[code][2]
        return code if len(code) == 3 else None

    def _find_nearest_airport(self, lat: float, lon: float) -> Optional[Tuple[str, float, str]]:
        nearest, min_dist = None, float("inf")
        for code, (alat, alon, name) in self.MAJOR_AIRPORTS.items():
            dist = self._haversine(lat, lon, alat, alon)
            if dist < min_dist:
                min_dist, nearest = dist, (name, dist, code)
        return nearest if nearest and nearest[1] <= 500 else None

    def _reverse_geocode(self, lat: float, lon: float) -> str:
        try:
            resp = httpx.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={"lat": lat, "lon": lon, "format": "json", "zoom": 10, "accept-language": "en"},
                headers={"User-Agent": "BRUNO-Assistant/2.0"},
                timeout=8,
            )
            if resp.status_code == 200:
                addr = resp.json().get("address", {})
                parts = []
                for key in ["city", "town", "village", "county", "state", "country"]:
                    if key in addr:
                        parts.append(addr[key])
                        if len(parts) >= 3:
                            break
                return ", ".join(parts) if parts else ""
        except Exception:
            pass
        return ""

    def _flight_search_response(self, origin: str, destination: str) -> Dict[str, Any]:
        formatted = (
            f"✈️ {origin.title()} → {destination.title()}\n\n"
            f"Search & book on:\n"
            f"  • google.com/flights\n"
            f"  • skyscanner.com\n"
            f"  • kayak.com\n"
            f"  • makemytrip.com"
        )
        return {"success": True, "origin": origin, "destination": destination, "formatted": formatted}

    def _parse_flight_search(self, query: str) -> tuple:
        q = query.lower()
        for p in ["search flights ", "find flights ", "flights ", "search for flights "]:
            if q.startswith(p):
                q = q[len(p):]
                break
        m = re.search(r'from\s+(.+?)\s+to\s+(.+?)$', q)
        if m:
            return m.group(1).strip(), m.group(2).strip()
        m = re.search(r'between\s+(.+?)\s+and\s+(.+?)$', q)
        if m:
            return m.group(1).strip(), m.group(2).strip()
        parts = re.split(r'\s+to\s+', q)
        if len(parts) == 2:
            return parts[0].strip(), parts[1].strip()
        return "", ""

    @staticmethod
    def _haversine(lat1, lon1, lat2, lon2) -> float:
        R = 6371
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
        a = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
        return R * 2 * math.asin(math.sqrt(a))

    @staticmethod
    def _heading_to_direction(heading: float) -> str:
        dirs = ["N","NNE","NE","ENE","E","ESE","SE","SSE","S","SSW","SW","WSW","W","WNW","NW","NNW"]
        return dirs[round(heading / 22.5) % 16]

    @staticmethod
    def _fmt_time(ts_str: str) -> str:
        """Format ISO timestamp to HH:MM UTC"""
        try:
            dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            return dt.strftime("%H:%M")
        except Exception:
            return ts_str