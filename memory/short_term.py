"""
BRUNO — Short-Term Memory
Maintains the current conversation context with a sliding window.
This is the "working memory" — what Bruno is currently thinking about.
"""

import time
from typing import Optional, List, Dict, Any
from datetime import datetime
from collections import deque

from config import settings
from config.logging_config import get_logger

logger = get_logger("memory.short_term")


class Message:
    """A single conversation message."""

    def __init__(
        self,
        role: str,
        content: str,
        timestamp: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        self.role = role  # "user", "assistant", "system"
        self.content = content
        self.timestamp = timestamp or time.time()
        self.metadata = metadata or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        }

    def to_chat_format(self) -> Dict[str, str]:
        """Format for LLM chat messages."""
        return {"role": self.role, "content": self.content}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        return cls(
            role=data["role"],
            content=data["content"],
            timestamp=data.get("timestamp", time.time()),
            metadata=data.get("metadata", {}),
        )

    def __repr__(self):
        preview = self.content[:50] + "..." if len(self.content) > 50 else self.content
        return f"Message(role='{self.role}', content='{preview}')"


class ShortTermMemory:
    """
    Short-term (working) memory for the current conversation.
    
    Features:
    - Sliding window of recent messages
    - Token-aware truncation
    - Turn counting
    - Context extraction for LLM
    - Session management
    """

    def __init__(self, max_messages: Optional[int] = None):
        self.max_messages = max_messages or settings.memory.max_short_term_messages
        self._messages: deque = deque(maxlen=self.max_messages)
        self._session_id: str = self._generate_session_id()
        self._turn_count: int = 0
        self._session_start: float = time.time()

        logger.info(
            f"ShortTermMemory initialized: max_messages={self.max_messages}, "
            f"session={self._session_id}"
        )

    # ════════════════════════════════════════════════════════
    # ADD / RETRIEVE MESSAGES
    # ════════════════════════════════════════════════════════

    def add(
        self,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
    ):
        """
        Add a message to short-term memory.
        
        Args:
            role: "user", "assistant", or "system"
            content: Message text
            metadata: Optional metadata (intent, tools used, etc.)
        """
        msg = Message(
            role=role,
            content=content,
            metadata=metadata or {},
        )
        self._messages.append(msg)

        if role == "user":
            self._turn_count += 1

        logger.debug(
            f"Added message: role={role}, len={len(content)}, "
            f"total={len(self._messages)}"
        )

    def add_user_message(self, content: str, **metadata):
        """Convenience: add a user message."""
        self.add("user", content, metadata)

    def add_assistant_message(self, content: str, **metadata):
        """Convenience: add an assistant message."""
        self.add("assistant", content, metadata)

    def add_system_message(self, content: str):
        """Convenience: add a system message."""
        self.add("system", content)

    def get_messages(
        self, limit: Optional[int] = None
    ) -> List[Message]:
        """
        Get recent messages.
        
        Args:
            limit: Max number to return (None = all)
        
        Returns:
            List of Message objects (oldest first)
        """
        messages = list(self._messages)
        if limit:
            messages = messages[-limit:]
        return messages

    def get_chat_messages(
        self, limit: Optional[int] = None
    ) -> List[Dict[str, str]]:
        """
        Get messages formatted for LLM chat API.
        
        Returns:
            [{"role": "user", "content": "..."}, ...]
        """
        messages = self.get_messages(limit)
        return [m.to_chat_format() for m in messages]

    def get_last_message(self, role: Optional[str] = None) -> Optional[Message]:
        """Get the last message, optionally filtered by role."""
        for msg in reversed(self._messages):
            if role is None or msg.role == role:
                return msg
        return None

    def get_last_user_message(self) -> Optional[str]:
        """Get the last user message content."""
        msg = self.get_last_message("user")
        return msg.content if msg else None

    def get_last_assistant_message(self) -> Optional[str]:
        """Get the last assistant message content."""
        msg = self.get_last_message("assistant")
        return msg.content if msg else None

    # ════════════════════════════════════════════════════════
    # CONTEXT BUILDING
    # ════════════════════════════════════════════════════════

    def get_context_string(
        self,
        max_messages: int = 10,
        include_system: bool = False,
    ) -> str:
        """
        Build a formatted context string from recent messages.
        Useful for injecting into prompts.
        """
        messages = self.get_messages(max_messages)
        
        lines = []
        for msg in messages:
            if msg.role == "system" and not include_system:
                continue
            
            role_label = {
                "user": "User",
                "assistant": "Bruno",
                "system": "System",
            }.get(msg.role, msg.role.title())
            
            lines.append(f"{role_label}: {msg.content}")

        return "\n".join(lines)

    def get_conversation_for_summary(self) -> str:
        """Get the full conversation formatted for summarization."""
        return self.get_context_string(
            max_messages=self.max_messages,
            include_system=False,
        )

    def get_recent_topics(self) -> List[str]:
        """Extract topics mentioned in recent conversation."""
        topics = []
        for msg in self.get_messages(limit=10):
            if msg.metadata.get("intent"):
                topics.append(msg.metadata["intent"])
        return list(set(topics))

    # ════════════════════════════════════════════════════════
    # SESSION MANAGEMENT
    # ════════════════════════════════════════════════════════

    @property
    def session_id(self) -> str:
        return self._session_id

    @property
    def turn_count(self) -> int:
        return self._turn_count

    @property
    def message_count(self) -> int:
        return len(self._messages)

    @property
    def is_empty(self) -> bool:
        return len(self._messages) == 0

    @property
    def session_duration(self) -> float:
        """Session duration in seconds."""
        return time.time() - self._session_start

    def clear(self):
        """Clear all messages and start fresh."""
        old_count = len(self._messages)
        self._messages.clear()
        self._turn_count = 0
        self._session_id = self._generate_session_id()
        self._session_start = time.time()
        logger.info(f"Short-term memory cleared ({old_count} messages)")

    def new_session(self):
        """Start a new session (clears memory)."""
        self.clear()
        logger.info(f"New session started: {self._session_id}")

    def should_summarize(self) -> bool:
        """Check if conversation is long enough to warrant summarization."""
        threshold = settings.memory.conversation_summary_threshold
        return self._turn_count >= threshold

    # ════════════════════════════════════════════════════════
    # SEARCH
    # ════════════════════════════════════════════════════════

    def search(self, query: str, max_results: int = 5) -> List[Message]:
        """Simple text search through recent messages."""
        query_lower = query.lower()
        results = []
        
        for msg in reversed(list(self._messages)):
            if query_lower in msg.content.lower():
                results.append(msg)
                if len(results) >= max_results:
                    break

        return results

    # ════════════════════════════════════════════════════════
    # SERIALIZATION
    # ════════════════════════════════════════════════════════

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "session_id": self._session_id,
            "turn_count": self._turn_count,
            "session_start": self._session_start,
            "messages": [m.to_dict() for m in self._messages],
        }

    def from_dict_restore(self, data: Dict[str, Any]):
        """Restore from dictionary."""
        self._session_id = data.get("session_id", self._session_id)
        self._turn_count = data.get("turn_count", 0)
        self._session_start = data.get("session_start", time.time())
        self._messages.clear()
        for msg_data in data.get("messages", []):
            self._messages.append(Message.from_dict(msg_data))

    # ════════════════════════════════════════════════════════
    # INTERNAL
    # ════════════════════════════════════════════════════════

    @staticmethod
    def _generate_session_id() -> str:
        """Generate a unique session ID."""
        return datetime.now().strftime("%Y%m%d_%H%M%S")

    def __len__(self):
        return len(self._messages)

    def __repr__(self):
        return (
            f"ShortTermMemory(messages={len(self._messages)}, "
            f"turns={self._turn_count}, session='{self._session_id}')"
        )