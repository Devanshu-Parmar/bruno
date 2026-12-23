"""
BRUNO — Birthday Tool
Manage birthdays, get reminders, auto-generate personalized wishes.
"""

import json
import random
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from pathlib import Path

from config import settings
from tools.base_tool import BaseTool


class BirthdayTool(BaseTool):
    name = "birthday"
    description = "Store birthdays, check upcoming ones, and generate birthday wishes."
    category = "lifestyle"
    actions = {
        "add": "Add a birthday",
        "add_birthday": "Add a birthday (alias)",
        "list": "List all saved birthdays",
        "list_birthdays": "List all saved birthdays (alias)",
        "check_today": "Check if anyone has a birthday today",
        "upcoming": "Show upcoming birthdays",
        "remove": "Remove a birthday",
        "generate_wish": "Generate a birthday wish message",
    }

    def __init__(self):
        super().__init__()
        self._file = Path(settings.BRUNO_DATA_DIR) / "birthdays.json"
        self._birthdays: List[Dict] = []
        self._llm = None

    async def initialize(self):
        self._file.parent.mkdir(parents=True, exist_ok=True)
        if self._file.exists():
            try:
                with open(self._file, "r") as f:
                    self._birthdays = json.load(f)
            except Exception:
                self._birthdays = []

        try:
            from core.llm.model_manager import ModelManager
            self._llm = ModelManager()
        except Exception:
            pass

        self._initialized = True

    def _save(self):
        with open(self._file, "w") as f:
            json.dump(self._birthdays, f, indent=2)

    def add(self, **kwargs) -> Dict[str, Any]:
        return self.add_birthday(**kwargs)

    def add_birthday(
        self,
        name: str = "",
        date_str: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Add a birthday."""
        # Try to parse from query if name/date not given
        if not name and query:
            parsed = self._parse_birthday_query(query)
            name = parsed.get("name", "")
            date_str = parsed.get("date", date_str)

        if not name:
            return {"formatted": "Whose birthday should I save? Give me a name and date."}
        if not date_str:
            return {"formatted": f"When is {name}'s birthday? (e.g., March 15 or 1990-03-15)"}

        # Try to parse date
        parsed_date = self._parse_date(date_str)
        if not parsed_date:
            return {"formatted": f"I couldn't understand the date '{date_str}'. Try: March 15 or 1990-03-15"}

        # Check for duplicates
        for b in self._birthdays:
            if b["name"].lower() == name.lower():
                b["date"] = parsed_date
                self._save()
                return {"success": True, "formatted": f"🎂 Updated {name}'s birthday to {parsed_date}."}

        self._birthdays.append({
            "name": name,
            "date": parsed_date,
            "added": datetime.now().isoformat(),
        })
        self._save()

        return {"success": True, "formatted": f"🎂 Birthday saved: {name} on {parsed_date}"}

    def list(self, **kwargs) -> Dict[str, Any]:
        return self.list_birthdays(**kwargs)

    def list_birthdays(self, **kwargs) -> Dict[str, Any]:
        """List all saved birthdays."""
        if not self._birthdays:
            return {"birthdays": [], "formatted": "No birthdays saved yet. Say 'add birthday [name] [date]' to add one."}

        lines = ["🎂 Saved birthdays:"]
        sorted_bdays = sorted(self._birthdays, key=lambda x: x["date"][5:] if len(x["date"]) >= 7 else x["date"])
        for b in sorted_bdays:
            display_date = self._format_date(b["date"])
            lines.append(f"  • {b['name']}: {display_date}")
        lines.append(f"\nTotal: {len(self._birthdays)} birthdays")
        return {"birthdays": self._birthdays, "count": len(self._birthdays), "formatted": "\n".join(lines)}

    def check_today(self, **kwargs) -> Dict[str, Any]:
        """Check if anyone has a birthday today."""
        today = date.today().strftime("%m-%d")
        matches = [b for b in self._birthdays if b["date"][5:] == today]

        if not matches:
            return {"birthdays_today": [], "formatted": "No birthdays today."}

        names = ", ".join(b["name"] for b in matches)
        return {
            "birthdays_today": matches,
            "formatted": f"🎂🎉 Birthday today: {names}! Don't forget to wish them!",
        }

    def upcoming(self, days: int = 30, query: str = "", **kwargs) -> Dict[str, Any]:
        """Show upcoming birthdays."""
        # Try to extract days from query
        if query:
            import re
            match = re.search(r'(\d+)\s*(?:day|week|month)', query.lower())
            if match:
                num = int(match.group(1))
                if "week" in query.lower():
                    days = num * 7
                elif "month" in query.lower():
                    days = num * 30
                else:
                    days = num

        today = date.today()
        upcoming_list = []

        for b in self._birthdays:
            try:
                bday = datetime.strptime(b["date"], "%Y-%m-%d").date()
                next_bday = bday.replace(year=today.year)
                if next_bday < today:
                    next_bday = next_bday.replace(year=today.year + 1)
                days_until = (next_bday - today).days

                if 0 <= days_until <= days:
                    age = next_bday.year - bday.year
                    upcoming_list.append({
                        "name": b["name"],
                        "date": b["date"],
                        "days_until": days_until,
                        "turning": age,
                    })
            except Exception:
                pass

        upcoming_list.sort(key=lambda x: x["days_until"])

        if not upcoming_list:
            return {"formatted": f"No birthdays in the next {days} days."}

        lines = [f"🎂 Upcoming birthdays (next {days} days):"]
        for u in upcoming_list:
            display_date = self._format_date(u["date"])
            if u["days_until"] == 0:
                lines.append(f"  🎉 {u['name']} — TODAY! (turning {u['turning']})")
            elif u["days_until"] == 1:
                lines.append(f"  ⏰ {u['name']} — TOMORROW! (turning {u['turning']})")
            elif u["days_until"] <= 7:
                lines.append(f"  📅 {u['name']} — in {u['days_until']} days ({display_date})")
            else:
                lines.append(f"  • {u['name']} — in {u['days_until']} days ({display_date})")

        return {"upcoming": upcoming_list, "formatted": "\n".join(lines)}

    def remove(self, name: str = "", query: str = "", **kwargs) -> Dict[str, Any]:
        """Remove a birthday."""
        search = (name or query).lower().strip()
        if not search:
            return {"formatted": "Whose birthday should I remove?"}

        for i, b in enumerate(self._birthdays):
            if b["name"].lower() == search or search in b["name"].lower():
                removed = self._birthdays.pop(i)
                self._save()
                return {"success": True, "formatted": f"✅ Removed {removed['name']}'s birthday."}

        return {"formatted": f"No birthday found for '{search}'."}

    def generate_wish(self, name: str = "", query: str = "", style: str = "", **kwargs) -> Dict[str, Any]:
        """Generate a birthday wish — uses LLM if available."""
        name = name or query or "friend"

        # Try LLM for personalized wish
        if self._llm and self._llm.is_available:
            style_hint = f" Style: {style}." if style else ""
            messages = [
                {"role": "system", "content": (
                    "Generate a warm, personalized birthday wish message. "
                    "Keep it to 2-3 sentences. Include emojis. "
                    "Be genuine, not generic." + style_hint
                )},
                {"role": "user", "content": f"Write a birthday wish for {name}"},
            ]
            try:
                result = self._llm.chat(messages=messages, temperature=0.8, max_tokens=200)
                wish = result.get("content", "").strip()
                if wish:
                    return {"wish": wish, "name": name, "formatted": f"🎂 Birthday wish for {name}:\n\n{wish}"}
            except Exception:
                pass

        # Fallback to templates
        wishes = [
            f"Happy Birthday, {name}! 🎂 Wishing you a fantastic year ahead filled with joy!",
            f"Happiest birthday to you, {name}! 🎉 May all your dreams come true this year!",
            f"Hey {name}, happy birthday! 🎈 Hope your day is as awesome as you are!",
            f"Wishing you the happiest of birthdays, {name}! 🥳 Cheers to another great year!",
            f"Happy Birthday {name}! 🌟 Another year of being amazing — enjoy every moment!",
        ]
        wish = random.choice(wishes)
        return {"wish": wish, "name": name, "formatted": wish}

    def _parse_birthday_query(self, query: str) -> Dict[str, str]:
        """Try to extract name and date from natural language."""
        import re

        # Patterns: "add birthday John March 15" or "John's birthday is March 15"
        patterns = [
            r"(?:add|save|set|store)\s+(?:birthday\s+(?:for\s+)?)?(\w+(?:\s+\w+)?)\s+(?:on\s+)?(.+)",
            r"(\w+(?:\s+\w+)?)'?s?\s+birthday\s+(?:is\s+)?(?:on\s+)?(.+)",
            r"birthday\s+(?:of\s+)?(\w+(?:\s+\w+)?)\s+(?:on\s+)?(.+)",
        ]

        for pattern in patterns:
            match = re.search(pattern, query, re.IGNORECASE)
            if match:
                return {"name": match.group(1).strip(), "date": match.group(2).strip()}

        return {}

    def _parse_date(self, date_str: str) -> Optional[str]:
        """Parse various date formats to YYYY-MM-DD."""
        import re

        # Already YYYY-MM-DD
        if re.match(r'\d{4}-\d{2}-\d{2}', date_str):
            return date_str

        # DD/MM/YYYY or MM/DD/YYYY
        if re.match(r'\d{1,2}/\d{1,2}/\d{4}', date_str):
            parts = date_str.split("/")
            return f"{parts[2]}-{parts[0]:0>2}-{parts[1]:0>2}"

        # Try dateparser
        try:
            import dateparser
            parsed = dateparser.parse(date_str)
            if parsed:
                return parsed.strftime("%Y-%m-%d")
        except ImportError:
            pass

        # Try manual month parsing
        months = {
            "january": "01", "february": "02", "march": "03", "april": "04",
            "may": "05", "june": "06", "july": "07", "august": "08",
            "september": "09", "october": "10", "november": "11", "december": "12",
            "jan": "01", "feb": "02", "mar": "03", "apr": "04",
            "jun": "06", "jul": "07", "aug": "08", "sep": "09",
            "oct": "10", "nov": "11", "dec": "12",
        }

        date_lower = date_str.lower().strip()
        for month_name, month_num in months.items():
            if month_name in date_lower:
                day_match = re.search(r'(\d{1,2})', date_lower.replace(month_name, ""))
                if day_match:
                    day = int(day_match.group(1))
                    year_match = re.search(r'(\d{4})', date_lower)
                    year = year_match.group(1) if year_match else "2000"
                    return f"{year}-{month_num}-{day:02d}"

        return None

    def _format_date(self, date_str: str) -> str:
        """Format YYYY-MM-DD to readable format."""
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
            return dt.strftime("%B %d, %Y")
        except Exception:
            return date_str