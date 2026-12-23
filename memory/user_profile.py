"""
BRUNO — User Profile Memory
Persistent storage of user facts, preferences, and personal info.
Stored as structured JSON for fast access without vector search.
"""

import json
import time
from typing import Optional, List, Dict, Any
from pathlib import Path
from datetime import datetime

from config import settings
from config.logging_config import get_logger

logger = get_logger("memory.user_profile")


class UserProfile:
    """
    Structured user profile with categories:
    
    - personal: Name, birthday, location, job, etc.
    - preferences: Favorite food, music, etc.
    - relationships: Family, friends, colleagues
    - schedule: Work hours, routines
    - contacts: Saved contact info
    - custom: Anything else
    """

    DEFAULT_PROFILE = {
        "personal": {
            "name": "",
            "birthday": "",
            "location": "",
            "job": "",
            "company": "",
            "timezone": "",
            "language": "en",
        },
        "preferences": {
            "food": [],
            "music": [],
            "movies": [],
            "hobbies": [],
            "travel": [],
            "wake_time": "",
            "sleep_time": "",
            "communication_style": "casual",
        },
        "relationships": {},
        "schedule": {
            "work_start": "",
            "work_end": "",
            "work_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
            "routines": [],
        },
        "contacts": {},
        "custom": {},
        "metadata": {
            "created_at": "",
            "updated_at": "",
            "interaction_count": 0,
            "last_seen": "",
        },
    }

    def __init__(self, profile_dir: Optional[str] = None):
        self.profile_dir = Path(
            profile_dir or settings.speaker_id.profiles_dir
        )
        self.profile_file = self.profile_dir / "default_user.json"
        self._profile: Dict[str, Any] = {}
        self._dirty: bool = False  # Track unsaved changes

        self._load()

    # ════════════════════════════════════════════════════════
    # LOAD / SAVE
    # ════════════════════════════════════════════════════════

    def _load(self):
        """Load profile from disk."""
        self.profile_dir.mkdir(parents=True, exist_ok=True)

        if self.profile_file.exists():
            try:
                with open(self.profile_file, "r") as f:
                    self._profile = json.load(f)
                logger.info(f"User profile loaded from {self.profile_file}")
            except (json.JSONDecodeError, IOError) as e:
                logger.error(f"Failed to load profile: {e}")
                self._profile = dict(self.DEFAULT_PROFILE)
                self._profile["metadata"]["created_at"] = datetime.now().isoformat()
        else:
            self._profile = dict(self.DEFAULT_PROFILE)
            self._profile["metadata"]["created_at"] = datetime.now().isoformat()
            self._save()
            logger.info("Created new user profile")

    def _save(self):
        """Save profile to disk."""
        self._profile["metadata"]["updated_at"] = datetime.now().isoformat()

        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            with open(self.profile_file, "w") as f:
                json.dump(self._profile, f, indent=2, ensure_ascii=False)
            self._dirty = False
            logger.debug("User profile saved")
        except IOError as e:
            logger.error(f"Failed to save profile: {e}")

    def save_if_dirty(self):
        """Save only if there are unsaved changes."""
        if self._dirty:
            self._save()

    # ════════════════════════════════════════════════════════
    # GET / SET
    # ════════════════════════════════════════════════════════

    def get(
        self, category: str, key: str, default: Any = None
    ) -> Any:
        """
        Get a profile value.
        
        Args:
            category: "personal", "preferences", "relationships", etc.
            key: The specific field
            default: Default value if not found
        
        Example:
            profile.get("personal", "name")
            profile.get("preferences", "food")
        """
        cat = self._profile.get(category, {})
        if isinstance(cat, dict):
            return cat.get(key, default)
        return default

    def set(self, category: str, key: str, value: Any):
        """
        Set a profile value.
        
        Args:
            category: Category name
            key: Field name
            value: Value to set
        
        Example:
            profile.set("personal", "name", "Arjun")
            profile.set("preferences", "food", ["biryani", "pasta"])
        """
        if category not in self._profile:
            self._profile[category] = {}
        
        self._profile[category][key] = value
        self._dirty = True
        
        logger.debug(f"Profile updated: {category}.{key} = {value}")

    def append(self, category: str, key: str, value: Any):
        """
        Append to a list-type profile value.
        
        Example:
            profile.append("preferences", "hobbies", "hiking")
        """
        if category not in self._profile:
            self._profile[category] = {}
        
        current = self._profile[category].get(key, [])
        if not isinstance(current, list):
            current = [current] if current else []
        
        if value not in current:
            current.append(value)
            self._profile[category][key] = current
            self._dirty = True
            logger.debug(f"Profile appended: {category}.{key} += {value}")

    def remove_from_list(self, category: str, key: str, value: Any):
        """Remove a value from a list-type profile field."""
        current = self.get(category, key, [])
        if isinstance(current, list) and value in current:
            current.remove(value)
            self.set(category, key, current)

    # ════════════════════════════════════════════════════════
    # CONVENIENCE GETTERS
    # ════════════════════════════════════════════════════════

    @property
    def name(self) -> str:
        return self.get("personal", "name", settings.BRUNO_USER_NAME)

    @name.setter
    def name(self, value: str):
        self.set("personal", "name", value)

    @property
    def location(self) -> str:
        return self.get("personal", "location", "")

    @location.setter
    def location(self, value: str):
        self.set("personal", "location", value)

    @property
    def birthday(self) -> str:
        return self.get("personal", "birthday", "")

    @birthday.setter
    def birthday(self, value: str):
        self.set("personal", "birthday", value)

    @property
    def interaction_count(self) -> int:
        return self.get("metadata", "interaction_count", 0)

    def increment_interaction(self):
        """Increment the interaction counter."""
        count = self.interaction_count + 1
        self.set("metadata", "interaction_count", count)
        self.set("metadata", "last_seen", datetime.now().isoformat())

    # ════════════════════════════════════════════════════════
    # RELATIONSHIPS
    # ════════════════════════════════════════════════════════

    def add_relationship(
        self,
        name: str,
        relation: str,
        details: Optional[Dict[str, str]] = None,
    ):
        """
        Add a person to the user's relationships.
        
        Example:
            profile.add_relationship("Sarah", "colleague", {"email": "sarah@work.com"})
        """
        relationships = self._profile.get("relationships", {})
        relationships[name] = {
            "relation": relation,
            "added": datetime.now().isoformat(),
            **(details or {}),
        }
        self._profile["relationships"] = relationships
        self._dirty = True
        logger.debug(f"Added relationship: {name} ({relation})")

    def get_relationship(self, name: str) -> Optional[Dict[str, str]]:
        """Get info about a person."""
        return self._profile.get("relationships", {}).get(name)

    def find_relationship_by_name(self, query: str) -> List[Dict[str, Any]]:
        """Search relationships by name (fuzzy)."""
        query_lower = query.lower()
        results = []
        for name, info in self._profile.get("relationships", {}).items():
            if query_lower in name.lower():
                results.append({"name": name, **info})
        return results

    # ════════════════════════════════════════════════════════
    # CONTACTS
    # ════════════════════════════════════════════════════════

    def add_contact(
        self,
        name: str,
        email: str = "",
        phone: str = "",
        **extra,
    ):
        """Add a contact."""
        contacts = self._profile.get("contacts", {})
        contacts[name] = {
            "email": email,
            "phone": phone,
            **extra,
            "added": datetime.now().isoformat(),
        }
        self._profile["contacts"] = contacts
        self._dirty = True

    def get_contact(self, name: str) -> Optional[Dict[str, str]]:
        """Get a contact by name."""
        return self._profile.get("contacts", {}).get(name)

    def search_contacts(self, query: str) -> List[Dict[str, Any]]:
        """Search contacts by name, email, or phone."""
        query_lower = query.lower()
        results = []
        for name, info in self._profile.get("contacts", {}).items():
            if (
                query_lower in name.lower()
                or query_lower in info.get("email", "").lower()
                or query_lower in info.get("phone", "")
            ):
                results.append({"name": name, **info})
        return results

    # ════════════════════════════════════════════════════════
    # BULK OPERATIONS
    # ════════════════════════════════════════════════════════

    def update_from_facts(self, facts: List[Dict[str, Any]]):
        """
        Update profile from extracted facts.
        
        Args:
            facts: List of {"category": str, "key": str, "value": Any, "confidence": float}
        """
        for fact in facts:
            category = fact.get("category", "custom")
            key = fact.get("key", "")
            value = fact.get("value", "")
            confidence = fact.get("confidence", 0.5)

            if not key or not value:
                continue

            # Only update if confidence is high enough
            if confidence < 0.6:
                continue

            # Map to profile categories
            category_map = {
                "personal": "personal",
                "preference": "preferences",
                "relationship": "relationships",
                "schedule": "schedule",
                "contact": "contacts",
            }
            mapped_category = category_map.get(category, "custom")

            if mapped_category == "relationships" and isinstance(value, str):
                self.add_relationship(value, key)
            elif mapped_category == "preferences":
                # Append to list if it's a list field
                current = self.get(mapped_category, key)
                if isinstance(current, list):
                    self.append(mapped_category, key, value)
                else:
                    self.set(mapped_category, key, value)
            else:
                self.set(mapped_category, key, value)

        self.save_if_dirty()
        logger.info(f"Profile updated with {len(facts)} facts")

    def to_context_string(self) -> str:
        """
        Convert profile to a string for LLM context injection.
        Only includes non-empty fields.
        """
        parts = []

        # Personal
        personal = self._profile.get("personal", {})
        personal_items = []
        if personal.get("name"):
            personal_items.append(f"Name: {personal['name']}")
        if personal.get("location"):
            personal_items.append(f"Location: {personal['location']}")
        if personal.get("job"):
            job = personal["job"]
            if personal.get("company"):
                job += f" at {personal['company']}"
            personal_items.append(f"Job: {job}")
        if personal.get("birthday"):
            personal_items.append(f"Birthday: {personal['birthday']}")
        
        if personal_items:
            parts.append("Personal: " + "; ".join(personal_items))

        # Preferences
        prefs = self._profile.get("preferences", {})
        pref_items = []
        for key, val in prefs.items():
            if val and key not in ("communication_style",):
                if isinstance(val, list) and val:
                    pref_items.append(f"{key}: {', '.join(str(v) for v in val)}")
                elif isinstance(val, str) and val:
                    pref_items.append(f"{key}: {val}")
        
        if pref_items:
            parts.append("Preferences: " + "; ".join(pref_items))

        # Relationships
        rels = self._profile.get("relationships", {})
        if rels:
            rel_items = [
                f"{name} ({info.get('relation', 'known')})"
                for name, info in rels.items()
            ]
            parts.append("People: " + "; ".join(rel_items[:10]))

        # Schedule
        schedule = self._profile.get("schedule", {})
        sched_items = []
        if schedule.get("work_start") and schedule.get("work_end"):
            sched_items.append(
                f"Work hours: {schedule['work_start']}-{schedule['work_end']}"
            )
        if sched_items:
            parts.append("Schedule: " + "; ".join(sched_items))

        return "\n".join(parts) if parts else "No profile data yet."

    def to_dict(self) -> Dict[str, Any]:
        """Get the full profile as a dictionary."""
        return dict(self._profile)

    def __repr__(self):
        name = self.name or "Unknown"
        count = self.interaction_count
        return f"UserProfile(name='{name}', interactions={count})"