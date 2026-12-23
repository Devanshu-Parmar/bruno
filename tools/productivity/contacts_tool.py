"""
BRUNO — Contacts Tool
Manages contacts stored in user profile.
"""

from typing import Dict, Any

from tools.base_tool import BaseTool


class ContactsTool(BaseTool):
    name = "contacts"
    description = "Look up, add, and manage contacts."
    category = "productivity"
    actions = {
        "search_contact": "Search contacts by name",
        "add_contact": "Add a new contact",
        "list_contacts": "List all contacts",
    }

    def __init__(self):
        super().__init__()
        self._profile = None

    async def initialize(self):
        try:
            from memory.user_profile import UserProfile
            self._profile = UserProfile()
        except Exception:
            pass
        self._initialized = True

    def search_contact(self, query: str = "", name: str = "", **kwargs) -> Dict[str, Any]:
        if not self._profile:
            return {"error": "Profile not available"}
        results = self._profile.search_contacts(name or query)
        if not results:
            return {"contacts": [], "formatted": f"No contacts found for '{name or query}'."}
        lines = ["Contacts found:"]
        for c in results:
            lines.append(f"  • {c['name']}: {c.get('email', '')} {c.get('phone', '')}")
        return {"contacts": results, "formatted": "\n".join(lines)}

    def add_contact(self, name: str = "", email: str = "", phone: str = "", **kwargs) -> Dict[str, Any]:
        if not self._profile:
            return {"error": "Profile not available"}
        if not name:
            return {"error": "Contact name required"}
        self._profile.add_contact(name=name, email=email, phone=phone)
        self._profile.save_if_dirty()
        return {"success": True, "formatted": f"Contact '{name}' added."}

    def list_contacts(self, **kwargs) -> Dict[str, Any]:
        if not self._profile:
            return {"error": "Profile not available"}
        contacts = self._profile.to_dict().get("contacts", {})
        if not contacts:
            return {"formatted": "No contacts saved."}
        lines = ["Your contacts:"]
        for name, info in contacts.items():
            lines.append(f"  • {name}: {info.get('email', '')} {info.get('phone', '')}")
        return {"contacts": contacts, "formatted": "\n".join(lines)}