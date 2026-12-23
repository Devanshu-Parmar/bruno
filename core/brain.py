"""
BRUNO — The Brain
Master orchestrator that ties everything together.
Single entry point for processing user input.
"""

import asyncio
import time
from typing import Optional, List, Dict, Any

from config import settings
from config.logging_config import get_logger, setup_logging
from core.llm.model_manager import ModelManager
from core.agent import Agent, AgentResponse

logger = get_logger("core.brain")


class Brain:
    """
    BRUNO's Brain — The master orchestrator.
    """

    def __init__(self):
        self._initialized = False
        self.llm: Optional[ModelManager] = None
        self.agent: Optional[Agent] = None
        self.memory = None
        self.tool_registry = None

        logger.info("Brain created (not yet initialized)")

    async def initialize(self):
        if self._initialized:
            logger.warning("Brain already initialized")
            return

        start_time = time.time()
        logger.info("Initializing Brain...")

        setup_logging(
            level=settings.BRUNO_LOG_LEVEL,
            log_dir=str(settings.logs_dir),
        )

        # ─── LLM ───
        logger.info("Initializing LLM...")
        self.llm = ModelManager()

        if not self.llm.is_available:
            logger.error(
                "No LLM available! Run: ollama serve && ollama pull llama3.1:8b"
            )

        # ─── TOOL REGISTRY ───
        logger.info("Initializing Tool Registry...")
        try:
            from tools.registry import ToolRegistry
            self.tool_registry = ToolRegistry()
            await self.tool_registry.initialize()
            tool_count = len(self.tool_registry.list_tools())
            logger.info(f"Tool Registry: {tool_count} tools loaded")
        except ImportError:
            logger.warning("Tool Registry not yet available")
            self.tool_registry = None
        except Exception as e:
            logger.warning(f"Tool Registry init failed: {e}")
            self.tool_registry = None

        # ─── MEMORY ───
        logger.info("Initializing Memory...")
        try:
            from memory.manager import MemoryManager
            self.memory = MemoryManager()
            # ★ FIXED: Pass model_manager so summarizer works
            await self.memory.initialize(model_manager=self.llm)
            logger.info("Memory system initialized")
        except ImportError as e:
            logger.warning(f"Memory system not available: {e}")
            self.memory = None
        except Exception as e:
            logger.warning(f"Memory init failed: {e}")
            self.memory = None

        # ─── AGENT ───
        logger.info("Initializing Agent...")
        self.agent = Agent(
            model_manager=self.llm,
            tool_registry=self.tool_registry,
            memory_manager=self.memory,
        )

        self._initialized = True
        elapsed = time.time() - start_time
        logger.info(f"Brain initialized in {elapsed:.1f}s")
        self._log_status()

    def initialize_sync(self):
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    pool.submit(asyncio.run, self.initialize()).result()
            else:
                loop.run_until_complete(self.initialize())
        except RuntimeError:
            asyncio.run(self.initialize())

    # ════════════════════════════════════════════════════════
    # MAIN PROCESSING
    # ════════════════════════════════════════════════════════

    async def process(self, user_input: str) -> AgentResponse:
        if not self._initialized:
            await self.initialize()

        if not user_input or not user_input.strip():
            return AgentResponse(
                text="I didn't catch that. Could you repeat?",
                intent="empty",
                confidence=0.0,
            )

        # ─── RETRIEVE MEMORIES ───
        user_profile = ""
        relevant_memories = ""

        if self.memory:
            try:
                # ★ FIXED: Get profile string
                profile = await self.memory.get_user_profile()
                if profile:
                    user_profile = str(profile)

                # ★ FIXED: Use retrieve_context() for formatted RAG context
                context = await self.memory.retrieve_context(user_input)
                if context:
                    relevant_memories = context

            except Exception as e:
                logger.warning(f"Memory retrieval error: {e}")

        # ─── PROCESS VIA AGENT ───
        response = await self.agent.process(
            user_input=user_input,
            user_profile=user_profile,
            relevant_memories=relevant_memories,
        )

        # ─── STORE IN MEMORY ───
        if self.memory:
            try:
                await self.memory.store_conversation(
                    user_input=user_input,
                    assistant_response=response.text,
                    intent=response.intent,
                )
            except Exception as e:
                logger.warning(f"Memory storage error: {e}")

        return response

    def process_sync(self, user_input: str) -> AgentResponse:
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    future = pool.submit(
                        asyncio.run, self.process(user_input)
                    )
                    return future.result()
            return loop.run_until_complete(self.process(user_input))
        except RuntimeError:
            return asyncio.run(self.process(user_input))

    # ════════════════════════════════════════════════════════
    # CONVERSATION MANAGEMENT
    # ════════════════════════════════════════════════════════

    def get_conversation_history(self) -> List[Dict[str, str]]:
        if self.agent:
            return self.agent.get_conversation_history()
        return []

    def clear_conversation(self):
        if self.agent:
            self.agent.clear_history()

    def set_confirmation_callback(self, callback):
        if self.agent:
            self.agent.set_confirmation_callback(callback)

    # ★ NEW: Direct access to memory for agent
    def get_user_profile(self):
        """Sync access to user profile for agent."""
        if self.memory and self.memory.profile:
            return self.memory.profile
        return None

    # ════════════════════════════════════════════════════════
    # STATUS & DIAGNOSTICS
    # ════════════════════════════════════════════════════════

    def get_status(self) -> Dict[str, Any]:
        status = {
            "initialized": self._initialized,
            "llm": self.llm.get_status() if self.llm else {"available": False},
            "tools": (
                self.tool_registry.list_tools()
                if self.tool_registry
                else []
            ),
            "memory": self.memory is not None,
            "user": settings.BRUNO_USER_NAME,
            "name": settings.BRUNO_NAME,
        }
        
        # ★ NEW: Include memory stats
        if self.memory:
            try:
                status["memory_stats"] = self.memory.get_stats()
            except Exception:
                pass
        
        return status

    def _log_status(self):
        status = self.get_status()
        
        memory_info = "✓"
        if self.memory:
            try:
                stats = self.memory.get_stats()
                lt = stats.get("long_term", {})
                if lt:
                    total = sum(lt.values()) if isinstance(lt, dict) else 0
                    memory_info = f"✓ ({total} records)"
            except Exception:
                pass

        logger.info("╔══════════════════════════════════════════╗")
        logger.info("║         🤖 BRUNO — Status                ║")
        logger.info("╠══════════════════════════════════════════╣")
        logger.info(f"║  LLM:     {status['llm'].get('backend', 'none'):>28} ║")
        logger.info(f"║  Model:   {status['llm'].get('model', 'none')[:28]:>28} ║")
        logger.info(f"║  Tools:   {len(status['tools']):>28} ║")
        logger.info(f"║  Memory:  {memory_info:>28} ║")
        logger.info(f"║  User:    {status['user']:>28} ║")
        logger.info("╚══════════════════════════════════════════╝")

    # ════════════════════════════════════════════════════════
    # LIFECYCLE
    # ════════════════════════════════════════════════════════

    async def shutdown(self):
        logger.info("Brain shutting down...")

        if self.memory:
            try:
                await self.memory.shutdown()
            except Exception as e:
                logger.error(f"Memory shutdown error: {e}")

        if self.llm:
            try:
                await self.llm.async_close()
            except Exception as e:
                logger.error(f"LLM shutdown error: {e}")

        if self.tool_registry:
            try:
                await self.tool_registry.shutdown()
            except Exception as e:
                logger.error(f"Tool registry shutdown error: {e}")

        self._initialized = False
        logger.info("Brain shut down complete")

    def shutdown_sync(self):
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    pool.submit(asyncio.run, self.shutdown()).result()
            else:
                loop.run_until_complete(self.shutdown())
        except RuntimeError:
            asyncio.run(self.shutdown())

    def __del__(self):
        try:
            if self._initialized:
                self.shutdown_sync()
        except Exception:
            pass