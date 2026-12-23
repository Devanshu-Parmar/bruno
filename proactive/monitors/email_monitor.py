"""
BRUNO — Email Monitor
Monitors Gmail for action items, meeting invites, and urgent messages.
"""

import re
from typing import List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("proactive.email_monitor")


class EmailMonitor:
    """
    Analyzes emails for actionable content.
    
    Detects:
    - Meeting invitations (date/time extraction)
    - Urgent/high-priority emails
    - Action items (requests to do something)
    - Deadlines mentioned in emails
    """

    URGENT_KEYWORDS = [
        "urgent", "asap", "immediately", "critical", "emergency",
        "deadline", "due today", "action required", "please respond",
        "important", "time sensitive",
    ]

    MEETING_PATTERNS = [
        r"meeting\s+(?:at|on)\s+(\d{1,2}[:\d]*\s*(?:am|pm|AM|PM)?)",
        r"(?:call|sync|standup|catch up)\s+(?:at|on)\s+(\d{1,2}[:\d]*\s*(?:am|pm|AM|PM)?)",
        r"(\d{1,2}:\d{2}\s*(?:am|pm|AM|PM))\s+(?:meeting|call|sync)",
        r"let'?s\s+(?:meet|talk|discuss)\s+(?:at|on)\s+(.+?)(?:\.|$)",
    ]

    def analyze_email(self, email: Dict[str, Any]) -> Dict[str, Any]:
        """
        Analyze a single email for actionable content.
        
        Returns:
            {
                "is_urgent": bool,
                "has_meeting": bool,
                "meeting_time": str or None,
                "has_action_item": bool,
                "suggested_action": str or None,
                "priority": "low" | "medium" | "high"
            }
        """
        subject = email.get("subject", "").lower()
        snippet = email.get("snippet", "").lower()
        combined = f"{subject} {snippet}"

        result = {
            "is_urgent": False,
            "has_meeting": False,
            "meeting_time": None,
            "has_action_item": False,
            "suggested_action": None,
            "priority": "low",
        }

        # Check urgency
        for keyword in self.URGENT_KEYWORDS:
            if keyword in combined:
                result["is_urgent"] = True
                result["priority"] = "high"
                break

        # Check for meetings
        for pattern in self.MEETING_PATTERNS:
            match = re.search(pattern, combined, re.IGNORECASE)
            if match:
                result["has_meeting"] = True
                result["meeting_time"] = match.group(1).strip()
                if result["priority"] == "low":
                    result["priority"] = "medium"
                result["suggested_action"] = (
                    f"Meeting detected at {result['meeting_time']}. "
                    "Check calendar for conflicts?"
                )
                break

        # Check for action items
        action_phrases = [
            "please", "could you", "can you", "would you",
            "need you to", "kindly", "action required",
            "follow up", "let me know", "respond",
        ]
        for phrase in action_phrases:
            if phrase in combined:
                result["has_action_item"] = True
                if result["priority"] == "low":
                    result["priority"] = "medium"
                break

        return result

    def analyze_batch(
        self, emails: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Analyze multiple emails and return those needing attention."""
        actionable = []
        for email in emails:
            analysis = self.analyze_email(email)
            if (
                analysis["is_urgent"]
                or analysis["has_meeting"]
                or analysis["has_action_item"]
            ):
                actionable.append({
                    "email": email,
                    "analysis": analysis,
                })
        return actionable