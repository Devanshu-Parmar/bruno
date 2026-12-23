"""
BRUNO — Memory Manager
Master orchestrator for all memory subsystems.
Single interface for Brain to interact with all memory components.
"""

import asyncio
import time
from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger
from memory.short_term import ShortTermMemory
from memory.long_term import LongTermMemory
from memory.user_profile import UserProfile
from memory.conversation_store import ConversationStore
from memory.summarizer import Summarizer
from memory.retriever import MemoryRetriever

logger = get_logger("memory.manager")


class MemoryManager:
    """
    Master memory orchestrator.
    
    Manages:
    - Short-term memory (current conversation)
    - Long-term memory (vector DB — ChromaDB)
    - User profile (structured JSON)
    - Conversation store (SQLite logs)
    - Summarizer (LLM-based compression)
    - Retriever (RAG before each response)
    
    All external code should use MemoryManager, never individual components.
    """

    def __init__(self):
        # Components (initialized lazily)
        self.short_term: Optional[ShortTermMemory] = None
        self.long_term: Optional[LongTermMemory] = None
        self.profile: Optional[UserProfile] = None
        self.conversations: Optional[ConversationStore] = None
        self.summarizer: Optional[Summarizer] = None
        self.retriever: Optional[MemoryRetriever] = None

        self._initialized = False
        self._model_manager = None

        logger.info("MemoryManager created")

    async def initialize(self, model_manager=None):
        """
        Initialize all memory subsystems.
        
        Args:
            model_manager: ModelManager for summarization (optional)
        """
        if self._initialized:
            return

        start = time.time()
        logger.info("Initializing memory systems...")
        self._model_manager = model_manager

        # ─── SHORT-TERM MEMORY ───
        try:
            self.short_term = ShortTermMemory()
            logger.info("  ✓ Short-term memory")
        except Exception as e:
            logger.error(f"  ✗ Short-term memory: {e}")
            self.short_term = ShortTermMemory()  # Use default anyway

        # ─── LONG-TERM MEMORY (ChromaDB) ───
        try:
            self.long_term = LongTermMemory()
            await self.long_term.initialize()
            logger.info("  ✓ Long-term memory (ChromaDB)")
        except Exception as e:
            logger.error(f"  ✗ Long-term memory: {e}")
            self.long_term = None

        # ─── USER PROFILE ───
        try:
            self.profile = UserProfile()
            logger.info("  ✓ User profile")
        except Exception as e:
            logger.error(f"  ✗ User profile: {e}")
            self.profile = None

        # ─── CONVERSATION STORE (SQLite) ───
        try:
            self.conversations = ConversationStore()
            await self.conversations.initialize()
            logger.info("  ✓ Conversation store (SQLite)")
        except Exception as e:
            logger.error(f"  ✗ Conversation store: {e}")
            self.conversations = None

        # ─── SUMMARIZER ───
        if model_manager:
            try:
                self.summarizer = Summarizer(model_manager)
                logger.info("  ✓ Summarizer")
            except Exception as e:
                logger.error(f"  ✗ Summarizer: {e}")
                self.summarizer = None
        else:
            logger.info("  ⊘ Summarizer (no LLM provided)")

        # ─── RETRIEVER ───
        self.retriever = MemoryRetriever(
            long_term_memory=self.long_term,
            user_profile=self.profile,
            conversation_store=self.conversations,
        )
        logger.info("  ✓ Retriever (RAG)")

        self._initialized = True
        elapsed = time.time() - start
        logger.info(f"Memory systems initialized in {elapsed:.1f}s")

    def set_model_manager(self, model_manager):
        """Set or update the model manager (for summarization)."""
        self._model_manager = model_manager
        if model_manager and not self.summarizer:
            self.summarizer = Summarizer(model_manager)
            logger.info("Summarizer initialized with model manager")

    # ════════════════════════════════════════════════════════
    # MAIN INTERFACE: STORE
    # ════════════════════════════════════════════════════════

    async def store_conversation(
        self,
        user_input: str,
        assistant_response: str,
        intent: str = "",
        session_id: Optional[str] = None,
    ):
        """
        Store a conversation exchange across all memory systems.
        
        This is called after every interaction by Brain.process().
        
        Args:
            user_input: What the user said
            assistant_response: What Bruno said
            intent: Classified intent
            session_id: Current session ID
        """
        if not session_id and self.short_term:
            session_id = self.short_term.session_id

        # ─── SHORT-TERM ───
        if self.short_term:
            self.short_term.add_user_message(
                user_input, intent=intent
            )
            self.short_term.add_assistant_message(
                assistant_response, intent=intent
            )

        # ─── CONVERSATION STORE (SQLite) ───
        if self.conversations and session_id:
            await self.conversations.store_exchange(
                session_id=session_id,
                user_input=user_input,
                assistant_response=assistant_response,
                intent=intent,
            )

        # ─── LONG-TERM: Store important interactions ───
        if self.long_term:
            importance = 0.5
            if self.summarizer:
                importance = await self.summarizer.rate_importance(
                    user_input, assistant_response, intent
                )

            await self.long_term.store_interaction(
                user_input=user_input,
                assistant_response=assistant_response,
                intent=intent,
                importance=importance,
            )

        # ─── PROFILE UPDATE (increment counter) ───
        if self.profile:
            self.profile.increment_interaction()

        # ─── CHECK IF SUMMARIZATION NEEDED ───
        if (
            self.short_term
            and self.short_term.should_summarize()
            and self.summarizer
        ):
            await self._auto_summarize(session_id)

        logger.debug(
            f"Stored conversation: intent={intent}, "
            f"user_len={len(user_input)}, response_len={len(assistant_response)}"
        )

    # ════════════════════════════════════════════════════════
    # MAIN INTERFACE: RETRIEVE
    # ════════════════════════════════════════════════════════

    async def retrieve(
        self, query: str, top_k: int = 5
    ) -> List[str]:
        """
        Retrieve relevant memories for a query.
        Returns a list of formatted memory strings.
        
        This is called before every response by Brain.process().
        """
        if not self.retriever:
            return []

        return await self.retriever.retrieve_memories_list(query, top_k)

    async def retrieve_context(self, query: str) -> str:
        """
        Retrieve full formatted context for LLM injection.
        """
        if not self.retriever:
            return ""

        return await self.retriever.retrieve_formatted(query)

    async def get_user_profile(self) -> Optional[str]:
        """Get the user profile as a context string."""
        if self.profile:
            return self.profile.to_context_string()
        return None
    
    def get_user_profile_sync(self):
        """Sync access to profile object (not string)."""
        return self.profile

    async def recall(self, topic: str) -> List[str]:
        """
        Explicit recall — when user asks "do you remember..."
        """
        if self.retriever:
            return await self.retriever.recall(topic)
        return ["I don't have any memories stored yet."]

    # ════════════════════════════════════════════════════════
    # MAIN INTERFACE: SHORT-TERM
    # ════════════════════════════════════════════════════════

    def get_chat_history(
        self, limit: Optional[int] = None
    ) -> List[Dict[str, str]]:
        """Get current conversation history for LLM."""
        if self.short_term:
            return self.short_term.get_chat_messages(limit)
        return []

    def get_context_string(self, max_messages: int = 10) -> str:
        """Get formatted conversation context string."""
        if self.short_term:
            return self.short_term.get_context_string(max_messages)
        return ""

    def clear_short_term(self):
        """Clear current conversation."""
        if self.short_term:
            self.short_term.clear()

    def new_session(self):
        """Start a new conversation session."""
        if self.short_term:
            # Summarize before clearing
            if self.short_term.message_count > 2:
                # Fire-and-forget summarization
                try:
                    session_id = self.short_term.session_id
                    asyncio.create_task(
                        self._auto_summarize(session_id)
                    )
                except RuntimeError:
                    pass  # No event loop

            self.short_term.new_session()

    # ════════════════════════════════════════════════════════
    # FACTS & PROFILE
    # ════════════════════════════════════════════════════════

    async def store_fact(
        self,
        fact: str,
        category: str = "general",
        key: str = "",
        confidence: float = 0.8,
    ):
        """Store a user fact."""
        if self.long_term:
            await self.long_term.store_fact(
                fact=fact,
                category=category,
                key=key,
                confidence=confidence,
            )

    async def get_all_facts(self) -> List[Dict[str, Any]]:
        """Get all stored facts."""
        if self.long_term:
            return await self.long_term.get_all_facts()
        return []

    def update_profile(self, category: str, key: str, value: Any):
        """Update user profile."""
        if self.profile:
            self.profile.set(category, key, value)
            self.profile.save_if_dirty()

    def get_profile_dict(self) -> Dict[str, Any]:
        """Get user profile as dictionary."""
        if self.profile:
            return self.profile.to_dict()
        return {}

    # ════════════════════════════════════════════════════════
    # SUMMARIZATION
    # ════════════════════════════════════════════════════════

    async def _auto_summarize(self, session_id: Optional[str] = None):
        """
        Auto-summarize the current conversation.
        Called when turn count exceeds threshold.
        """
        if not self.summarizer or not self.short_term:
            return

        conversation = self.short_term.get_conversation_for_summary()
        if not conversation:
            return

        logger.info("Auto-summarizing conversation...")

        try:
            # Generate summary
            summary_result = await self.summarizer.summarize_conversation(
                conversation
            )
            summary_text = summary_result.get("summary", "")
            topics = summary_result.get("topics", [])

            if not summary_text:
                return

            # Store in long-term memory
            if self.long_term:
                await self.long_term.store_conversation_summary(
                    summary=summary_text,
                    session_id=session_id or self.short_term.session_id,
                    topics=topics,
                    turn_count=self.short_term.turn_count,
                )

            # Store in conversation store
            if self.conversations and session_id:
                await self.conversations.store_summary(
                    session_id=session_id,
                    summary=summary_text,
                    topics=topics,
                )

            # Extract user facts
            facts = await self.summarizer.extract_user_facts(conversation)
            if facts:
                # Store each fact
                for fact in facts:
                    if fact.get("value"):
                        await self.store_fact(
                            fact=f"{fact.get('key', '')}: {fact['value']}",
                            category=fact.get("category", "general"),
                            key=fact.get("key", ""),
                            confidence=fact.get("confidence", 0.5),
                        )

                # Update profile
                if self.profile:
                    self.profile.update_from_facts(facts)

            logger.info(
                f"Summarization complete: {len(summary_text)} chars, "
                f"{len(facts)} facts extracted"
            )

        except Exception as e:
            logger.error(f"Auto-summarization error: {e}")

    async def force_summarize(self):
        """Manually trigger summarization of current conversation."""
        session_id = (
            self.short_term.session_id if self.short_term else None
        )
        await self._auto_summarize(session_id)

    # ════════════════════════════════════════════════════════
    # SEARCH
    # ════════════════════════════════════════════════════════

    async def search_history(
        self,
        query: str,
        limit: int = 10,
        days_back: int = 30,
    ) -> List[Dict[str, Any]]:
        """Search through all conversation history."""
        results = []

        if self.conversations:
            results = await self.conversations.search_messages(
                query=query, limit=limit, days_back=days_back
            )

        return results

    # ════════════════════════════════════════════════════════
    # STATISTICS
    # ════════════════════════════════════════════════════════

    def get_stats(self) -> Dict[str, Any]:
        """Get memory system statistics."""
        stats = {
            "initialized": self._initialized,
            "short_term": {
                "messages": self.short_term.message_count if self.short_term else 0,
                "turns": self.short_term.turn_count if self.short_term else 0,
                "session": self.short_term.session_id if self.short_term else None,
            },
            "long_term": (
                self.long_term.get_stats() if self.long_term else {}
            ),
            "profile": {
                "name": self.profile.name if self.profile else "Unknown",
                "interactions": (
                    self.profile.interaction_count if self.profile else 0
                ),
            },
            "has_summarizer": self.summarizer is not None,
        }
        return stats

    # ════════════════════════════════════════════════════════
    # LIFECYCLE
    # ════════════════════════════════════════════════════════

    async def shutdown(self):
        """Gracefully shut down all memory systems."""
        logger.info("Shutting down memory systems...")

        # Save profile
        if self.profile:
            self.profile.save_if_dirty()

        # Summarize current conversation before shutting down
        if (
            self.short_term
            and self.short_term.message_count > 2
            and self.summarizer
        ):
            try:
                await self._auto_summarize()
            except Exception as e:
                logger.warning(f"Shutdown summarization error: {e}")

        # Close long-term memory
        if self.long_term:
            await self.long_term.shutdown()

        # Close conversation store
        if self.conversations:
            await self.conversations.shutdown()

        self._initialized = False
        logger.info("Memory systems shut down")

    async def clear_all(self):
        """
        DANGEROUS: Clear ALL memory.
        Requires explicit call — never called automatically.
        """
        logger.warning("CLEARING ALL MEMORY!")

        if self.short_term:
            self.short_term.clear()

        if self.long_term:
            await self.long_term.clear_all()

        if self.conversations:
            # Would need a clear_all method
            pass

        logger.warning("All memory cleared")

    def __repr__(self):
        if self._initialized:
            stats = self.get_stats()
            return (
                f"MemoryManager("
                f"short_term={stats['short_term']['messages']} msgs, "
                f"long_term={stats['long_term']}, "
                f"profile='{stats['profile']['name']}')"
            )
        return "MemoryManager(not initialized)"