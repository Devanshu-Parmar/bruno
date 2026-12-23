"""
BRUNO — Memory Retriever (RAG)
Retrieval-Augmented Generation: finds relevant memories before each response.
Combines vector search, profile lookup, and conversation search.
"""

from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger

logger = get_logger("memory.retriever")


class MemoryRetriever:
    """
    RAG (Retrieval-Augmented Generation) engine.
    
    Before every response, retrieves:
    1. Relevant long-term memories (vector search)
    2. User profile facts
    3. Recent conversation context
    
    Combines and formats them for LLM context injection.
    """

    def __init__(
        self,
        long_term_memory=None,
        user_profile=None,
        conversation_store=None,
    ):
        """
        Args:
            long_term_memory: LongTermMemory instance
            user_profile: UserProfile instance
            conversation_store: ConversationStore instance
        """
        self.long_term = long_term_memory
        self.profile = user_profile
        self.conversations = conversation_store

        logger.info("MemoryRetriever initialized")

    async def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
        include_profile: bool = True,
        include_conversations: bool = True,
        include_facts: bool = True,
    ) -> Dict[str, Any]:
        """
        Retrieve all relevant context for a query.
        
        Args:
            query: The user's current input
            top_k: Max results per source
            include_profile: Include user profile
            include_conversations: Include past conversations
            include_facts: Include stored facts
        
        Returns:
            {
                "memories": [str],           # Formatted memory strings
                "profile": str,              # User profile context
                "past_conversations": [str],  # Relevant past chats
                "facts": [str],              # User facts
                "formatted_context": str,     # Combined context string
            }
        """
        top_k = top_k or settings.memory.retrieval_top_k
        result = {
            "memories": [],
            "profile": "",
            "past_conversations": [],
            "facts": [],
            "formatted_context": "",
        }

        # ─── 1. VECTOR SEARCH (Long-term memory) ───
        if self.long_term and include_conversations:
            try:
                memories = await self.long_term.search_all(
                    query=query, top_k=top_k
                )
                result["memories"] = [
                    self._format_memory(m) for m in memories
                ]
            except Exception as e:
                logger.warning(f"Long-term memory search error: {e}")

        # ─── 2. USER PROFILE ───
        if self.profile and include_profile:
            try:
                result["profile"] = self.profile.to_context_string()
            except Exception as e:
                logger.warning(f"Profile retrieval error: {e}")

        # ─── 3. FACTS ───
        if self.long_term and include_facts:
            try:
                facts = await self.long_term.search(
                    query=query,
                    collection="facts",
                    top_k=top_k,
                )
                result["facts"] = [
                    f["text"] for f in facts
                ]
            except Exception as e:
                logger.warning(f"Facts retrieval error: {e}")

        # ─── 4. PAST CONVERSATIONS ───
        if self.conversations and include_conversations:
            try:
                past = await self.conversations.search_messages(
                    query=query,
                    limit=top_k,
                    days_back=30,
                )
                result["past_conversations"] = [
                    f"{m['role'].title()}: {m['content']}"
                    for m in past
                ]
            except Exception as e:
                logger.warning(f"Conversation search error: {e}")

        # ─── 5. FORMAT COMBINED CONTEXT ───
        result["formatted_context"] = self._format_context(result)

        memory_count = (
            len(result["memories"])
            + len(result["facts"])
            + len(result["past_conversations"])
        )
        logger.debug(f"Retrieved {memory_count} relevant items for: '{query[:50]}'")

        return result

    async def retrieve_formatted(self, query: str) -> str:
        """
        Convenience method: retrieve and return just the formatted context string.
        Used by Brain.process() for quick context injection.
        """
        result = await self.retrieve(query)
        return result["formatted_context"]

    async def retrieve_memories_list(
        self, query: str, top_k: int = 5
    ) -> List[str]:
        """
        Convenience: return just a list of relevant memory strings.
        """
        result = await self.retrieve(query, top_k=top_k)
        
        all_items = []
        all_items.extend(result["memories"])
        all_items.extend(result["facts"])
        
        return all_items[:top_k]

    # ════════════════════════════════════════════════════════
    # FORMATTING
    # ════════════════════════════════════════════════════════

    def _format_memory(self, memory: Dict[str, Any]) -> str:
        """Format a single memory result for display."""
        text = memory.get("text", "")
        similarity = memory.get("similarity", 0)
        collection = memory.get("collection", "")
        metadata = memory.get("metadata", {})

        timestamp = metadata.get("timestamp", "")
        if timestamp:
            # Extract just the date
            date_part = timestamp[:10] if len(timestamp) >= 10 else timestamp
            return f"[{date_part}] {text}"

        return text

    def _format_context(self, retrieval_result: Dict[str, Any]) -> str:
        """Format all retrieved context into a single string for the LLM."""
        sections = []

        # Profile
        if retrieval_result["profile"]:
            sections.append(
                f"USER PROFILE:\n{retrieval_result['profile']}"
            )

        # Facts
        if retrieval_result["facts"]:
            facts_str = "\n".join(
                f"  • {f}" for f in retrieval_result["facts"][:5]
            )
            sections.append(f"KNOWN FACTS:\n{facts_str}")

        # Memories
        if retrieval_result["memories"]:
            memories_str = "\n".join(
                f"  • {m}" for m in retrieval_result["memories"][:5]
            )
            sections.append(f"RELEVANT MEMORIES:\n{memories_str}")

        # Past conversations
        if retrieval_result["past_conversations"]:
            past_str = "\n".join(
                f"  {p}" for p in retrieval_result["past_conversations"][:5]
            )
            sections.append(f"RELATED PAST CONVERSATIONS:\n{past_str}")

        if not sections:
            return ""

        return "\n\n".join(sections)

    # ════════════════════════════════════════════════════════
    # SPECIALIZED RETRIEVAL
    # ════════════════════════════════════════════════════════

    async def get_user_context(self) -> str:
        """Get just the user profile context."""
        if self.profile:
            return self.profile.to_context_string()
        return ""

    async def recall(self, topic: str) -> List[str]:
        """
        Explicit recall: user asks 'do you remember...'
        Does a broader search with lower threshold.
        """
        if not self.long_term:
            return ["I don't have any memories stored yet."]

        results = await self.long_term.search_all(
            query=topic,
            top_k=10,
        )

        if not results:
            # Try conversation store
            if self.conversations:
                past = await self.conversations.search_messages(
                    query=topic, limit=5, days_back=365
                )
                if past:
                    return [
                        f"On {m.get('timestamp', '?')[:10]}, "
                        f"you said: \"{m['content'][:100]}\""
                        for m in past
                    ]

            return ["I don't recall anything about that."]

        return [self._format_memory(m) for m in results]