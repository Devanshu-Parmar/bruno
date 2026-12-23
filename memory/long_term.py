"""
BRUNO — Long-Term Memory (Vector Database)
Stores and retrieves memories using ChromaDB with sentence embeddings.
This is BRUNO's persistent memory across conversations.
"""

import sys
try:
    __import__('pysqlite3')
    sys.modules['sqlite3'] = sys.modules.pop('pysqlite3')
except ImportError:
    pass

import time
import uuid
import json
from typing import Optional, List, Dict, Any
from datetime import datetime
from pathlib import Path

from config import settings
from config.logging_config import get_logger

logger = get_logger("memory.long_term")


class LongTermMemory:
    """
    ChromaDB-backed vector memory for persistent storage and retrieval.
    
    Collections:
    - conversations: Summaries of past conversations
    - facts: Extracted user facts and preferences
    - interactions: Individual notable exchanges
    """

    def __init__(
        self,
        persist_dir: Optional[str] = None,
        embedding_model: Optional[str] = None,
    ):
        self.persist_dir = persist_dir or settings.memory.chroma_persist_dir
        self.embedding_model_name = (
            embedding_model or settings.memory.embedding_model
        )
        
        self._client = None
        self._embedding_fn = None
        self._collections: Dict[str, Any] = {}
        self._initialized = False

        logger.info(
            f"LongTermMemory created: persist_dir={self.persist_dir}, "
            f"embedding={self.embedding_model_name}"
        )

    async def initialize(self):
        """Initialize ChromaDB and embedding model."""
        if self._initialized:
            return

        start = time.time()

        # ─── ENSURE DIRECTORY ───
        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)

        # ─── INITIALIZE CHROMADB ───
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            self._client = chromadb.PersistentClient(
                path=self.persist_dir,
                settings=ChromaSettings(
                    anonymized_telemetry=False,
                    allow_reset=True,
                ),
            )
            logger.info("ChromaDB client initialized")
        except Exception as e:
            logger.error(f"ChromaDB init failed: {e}")
            raise

        # ─── INITIALIZE EMBEDDING FUNCTION ───
        try:
            self._embedding_fn = self._create_embedding_function()
            logger.info(f"Embedding model loaded: {self.embedding_model_name}")
        except Exception as e:
            logger.error(f"Embedding model init failed: {e}")
            raise

        # ─── CREATE COLLECTIONS ───
        self._collections["conversations"] = self._client.get_or_create_collection(
            name="conversations",
            embedding_function=self._embedding_fn,
            metadata={"description": "Conversation summaries"},
        )

        self._collections["facts"] = self._client.get_or_create_collection(
            name="user_facts",
            embedding_function=self._embedding_fn,
            metadata={"description": "User facts and preferences"},
        )

        self._collections["interactions"] = self._client.get_or_create_collection(
            name="interactions",
            embedding_function=self._embedding_fn,
            metadata={"description": "Notable individual exchanges"},
        )

        self._initialized = True
        elapsed = time.time() - start
        
        counts = {
            name: col.count() for name, col in self._collections.items()
        }
        logger.info(
            f"LongTermMemory initialized in {elapsed:.1f}s. "
            f"Records: {counts}"
        )

    def _create_embedding_function(self):
        """Create the ChromaDB embedding function."""
        try:
            from chromadb.utils.embedding_functions import (
                SentenceTransformerEmbeddingFunction,
            )
            return SentenceTransformerEmbeddingFunction(
                model_name=self.embedding_model_name,
            )
        except ImportError:
            logger.warning(
                "SentenceTransformer embedding not available. "
                "Using ChromaDB default."
            )
            return None

    def _ensure_initialized(self):
        """Check that the system is initialized."""
        if not self._initialized:
            raise RuntimeError(
                "LongTermMemory not initialized. Call initialize() first."
            )

    # ════════════════════════════════════════════════════════
    # STORE
    # ════════════════════════════════════════════════════════

    async def store_conversation_summary(
        self,
        summary: str,
        session_id: str,
        topics: Optional[List[str]] = None,
        turn_count: int = 0,
    ):
        """
        Store a conversation summary for later retrieval.
        
        Args:
            summary: Conversation summary text
            session_id: Session identifier
            topics: List of topics discussed
            turn_count: Number of turns in the conversation
        """
        self._ensure_initialized()

        doc_id = f"conv_{session_id}_{uuid.uuid4().hex[:8]}"
        
        metadata = {
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "topics": json.dumps(topics or []),
            "turn_count": turn_count,
            "type": "conversation_summary",
        }

        try:
            self._collections["conversations"].add(
                ids=[doc_id],
                documents=[summary],
                metadatas=[metadata],
            )
            logger.debug(f"Stored conversation summary: {doc_id}")
        except Exception as e:
            logger.error(f"Failed to store conversation summary: {e}")

    async def store_fact(
        self,
        fact: str,
        category: str = "general",
        key: str = "",
        confidence: float = 0.8,
        source: str = "conversation",
    ):
        """
        Store a user fact or preference.
        
        Args:
            fact: The fact text (e.g., "User lives in Mumbai")
            category: Category (personal, preference, relationship, etc.)
            key: Short label for the fact
            confidence: How confident we are (0-1)
            source: Where this fact came from
        """
        self._ensure_initialized()

        doc_id = f"fact_{uuid.uuid4().hex[:12]}"

        # Check if similar fact already exists
        existing = await self._find_similar_fact(fact)
        if existing:
            # Update existing instead of duplicating
            logger.debug(f"Similar fact exists, updating: {existing['id']}")
            try:
                self._collections["facts"].update(
                    ids=[existing["id"]],
                    documents=[fact],
                    metadatas=[{
                        "category": category,
                        "key": key or existing.get("key", ""),
                        "confidence": confidence,
                        "source": source,
                        "updated_at": datetime.now().isoformat(),
                        "created_at": existing.get("created_at", datetime.now().isoformat()),
                    }],
                )
                return
            except Exception:
                pass  # Fall through to add new

        metadata = {
            "category": category,
            "key": key,
            "confidence": confidence,
            "source": source,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        try:
            self._collections["facts"].add(
                ids=[doc_id],
                documents=[fact],
                metadatas=[metadata],
            )
            logger.debug(f"Stored fact: {key or fact[:50]}")
        except Exception as e:
            logger.error(f"Failed to store fact: {e}")

    async def store_interaction(
        self,
        user_input: str,
        assistant_response: str,
        intent: str = "",
        importance: float = 0.5,
    ):
        """
        Store a notable interaction.
        Only stores interactions above an importance threshold.
        
        Args:
            user_input: What the user said
            assistant_response: What Bruno said
            intent: Classified intent
            importance: How important this interaction is (0-1)
        """
        self._ensure_initialized()

        # Only store important interactions
        if importance < 0.4:
            return

        doc_id = f"int_{uuid.uuid4().hex[:12]}"
        document = f"User: {user_input}\nBruno: {assistant_response}"

        metadata = {
            "user_input": user_input[:500],  # Limit metadata size
            "intent": intent,
            "importance": importance,
            "timestamp": datetime.now().isoformat(),
        }

        try:
            self._collections["interactions"].add(
                ids=[doc_id],
                documents=[document],
                metadatas=[metadata],
            )
            logger.debug(f"Stored interaction: {intent}")
        except Exception as e:
            logger.error(f"Failed to store interaction: {e}")

    # ════════════════════════════════════════════════════════
    # RETRIEVE
    # ════════════════════════════════════════════════════════

    async def search(
        self,
        query: str,
        collection: str = "conversations",
        top_k: Optional[int] = None,
        min_similarity: Optional[float] = None,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Search a collection for relevant memories."""
        self._ensure_initialized()

        col = self._collections.get(collection)
        if not col:
            logger.debug(f"Collection '{collection}' not found")
            return []

        try:
            count = col.count()
            if count < 2:
                logger.debug(f"Collection '{collection}' has {count} records, skipping search")
                return []
        except Exception:
            return []

        top_k = top_k or settings.memory.retrieval_top_k
        min_similarity = min_similarity or settings.memory.similarity_threshold

        try:
            query_params = {
                "query_texts": [query],
                "n_results": min(top_k, count),
            }

            if filters:
                query_params["where"] = filters

            results = col.query(**query_params)

            parsed_results = []
            if results and results.get("documents"):
                for i, doc in enumerate(results["documents"][0]):
                    distance = results["distances"][0][i] if results.get("distances") else 0
                    similarity = max(0, 1 - distance)

                    if similarity >= min_similarity:
                        parsed_results.append({
                            "id": results["ids"][0][i],
                            "text": doc,
                            "metadata": results["metadatas"][0][i] if results.get("metadatas") else {},
                            "similarity": round(similarity, 4),
                        })

            logger.debug(
                f"Search '{query[:50]}' in {collection}: "
                f"{len(parsed_results)}/{count} results above threshold"
            )
            return parsed_results

        except Exception as e:
            if "hnsw" in str(e).lower() or "nothing found on disk" in str(e).lower():
                logger.debug(f"Collection '{collection}' index not ready yet: {e}")
            else:
                logger.error(f"Search error in {collection}: {e}")
            return []
    async def search_all(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Search across ALL collections and merge results.
        
        Returns combined, deduplicated, sorted results.
        """
        top_k = top_k or settings.memory.retrieval_top_k
        all_results = []

        for collection_name in self._collections:
            results = await self.search(
                query=query,
                collection=collection_name,
                top_k=top_k,
            )
            for r in results:
                r["collection"] = collection_name
            all_results.extend(results)

        # Sort by similarity and deduplicate
        all_results.sort(key=lambda x: x["similarity"], reverse=True)
        
        # Deduplicate by text similarity (simple approach)
        seen_texts = set()
        unique_results = []
        for r in all_results:
            text_key = r["text"][:100].lower()
            if text_key not in seen_texts:
                seen_texts.add(text_key)
                unique_results.append(r)

        return unique_results[:top_k]

    async def get_all_facts(
        self,
        category: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get all stored facts, optionally filtered by category."""
        self._ensure_initialized()

        col = self._collections["facts"]
        if col.count() == 0:
            return []

        try:
            params = {}
            if category:
                params["where"] = {"category": category}

            results = col.get(**params)

            facts = []
            if results and results["documents"]:
                for i, doc in enumerate(results["documents"]):
                    facts.append({
                        "id": results["ids"][i],
                        "text": doc,
                        "metadata": results["metadatas"][i] if results.get("metadatas") else {},
                    })

            return facts

        except Exception as e:
            logger.error(f"Failed to get facts: {e}")
            return []

    async def get_recent_conversations(
        self, limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Get the most recent conversation summaries."""
        self._ensure_initialized()

        col = self._collections["conversations"]
        if col.count() == 0:
            return []

        try:
            results = col.get(
                limit=limit,
            )

            conversations = []
            if results and results["documents"]:
                for i, doc in enumerate(results["documents"]):
                    meta = results["metadatas"][i] if results.get("metadatas") else {}
                    conversations.append({
                        "id": results["ids"][i],
                        "summary": doc,
                        "metadata": meta,
                    })

            # Sort by timestamp (newest first)
            conversations.sort(
                key=lambda x: x.get("metadata", {}).get("timestamp", ""),
                reverse=True,
            )

            return conversations[:limit]

        except Exception as e:
            logger.error(f"Failed to get recent conversations: {e}")
            return []

    # ════════════════════════════════════════════════════════
    # DELETE
    # ════════════════════════════════════════════════════════

    async def delete_fact(self, fact_id: str):
        """Delete a specific fact by ID."""
        self._ensure_initialized()
        try:
            self._collections["facts"].delete(ids=[fact_id])
            logger.info(f"Deleted fact: {fact_id}")
        except Exception as e:
            logger.error(f"Failed to delete fact: {e}")

    async def clear_collection(self, collection_name: str):
        """Clear all entries from a collection."""
        self._ensure_initialized()
        if collection_name in self._collections:
            col = self._collections[collection_name]
            # ChromaDB doesn't have a clear method, delete and recreate
            self._client.delete_collection(collection_name)
            self._collections[collection_name] = self._client.get_or_create_collection(
                name=collection_name,
                embedding_function=self._embedding_fn,
            )
            logger.info(f"Cleared collection: {collection_name}")

    async def clear_all(self):
        """Clear ALL memory. Use with extreme caution."""
        for name in list(self._collections.keys()):
            await self.clear_collection(name)
        logger.warning("ALL long-term memory cleared!")

    # ════════════════════════════════════════════════════════
    # INTERNAL HELPERS
    # ════════════════════════════════════════════════════════

    async def _find_similar_fact(
        self, fact: str, threshold: float = 0.85
    ) -> Optional[Dict[str, Any]]:
        """Check if a similar fact already exists."""
        results = await self.search(
            query=fact,
            collection="facts",
            top_k=1,
            min_similarity=threshold,
        )
        
        if results:
            return {
                "id": results[0]["id"],
                "text": results[0]["text"],
                **results[0].get("metadata", {}),
            }
        return None

    def get_stats(self) -> Dict[str, int]:
        """Get counts for each collection."""
        self._ensure_initialized()
        return {
            name: col.count() for name, col in self._collections.items()
        }

    async def shutdown(self):
        """Clean shutdown."""
        # ChromaDB PersistentClient auto-persists
        logger.info("LongTermMemory shut down")
        self._initialized = False

    def __repr__(self):
        if self._initialized:
            stats = self.get_stats()
            return f"LongTermMemory(stats={stats})"
        return "LongTermMemory(not initialized)"