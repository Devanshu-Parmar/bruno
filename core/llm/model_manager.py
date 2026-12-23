"""
BRUNO — LLM Model Manager
Manages model lifecycle: selection, loading, switching, fallback.
Provides a unified interface regardless of backend.
"""

import time
from typing import Optional, List, Dict, Any, Generator, AsyncGenerator

from config import settings
from config.logging_config import get_logger
from core.llm.ollama_backend import OllamaBackend
from core.llm.llamacpp_backend import LlamaCppBackend
from core.llm.prompt_templates import PromptTemplates

logger = get_logger("llm.manager")


class ModelManager:
    """
    Unified LLM interface.
    
    Tries Ollama first, falls back to llama-cpp-python.
    Provides consistent chat/stream/classify/extract_json methods
    regardless of which backend is active.
    """

    def __init__(self):
        self._ollama: Optional[OllamaBackend] = None
        self._llamacpp: Optional[LlamaCppBackend] = None
        self._active_backend: Optional[str] = None
        self.prompts = PromptTemplates()

        self._init_backends()

    def _init_backends(self):
        """Initialize available backends."""
        cfg = settings.llm

        # ─── TRY OLLAMA FIRST ───
        if cfg.backend == "ollama" or cfg.backend == "auto":
            self._ollama = OllamaBackend(
                model=cfg.ollama_model,
                host=cfg.ollama_host,
            )
            if self._ollama.is_available():
                self._active_backend = "ollama"
                logger.info(
                    f"Using Ollama backend: {cfg.ollama_model}"
                )
                return
            else:
                logger.warning("Ollama not available, trying fallback...")

        # ─── FALLBACK TO LLAMA.CPP ───
        if cfg.llamacpp_model_path:
            self._llamacpp = LlamaCppBackend(
                model_path=cfg.llamacpp_model_path,
                n_ctx=cfg.context_length,
            )
            if self._llamacpp.is_available():
                self._active_backend = "llamacpp"
                logger.info(
                    f"Using llama.cpp backend: {cfg.llamacpp_model_path}"
                )
                return

        # ─── TRY OLLAMA EVEN IF NOT PREFERRED ───
        if self._ollama is None:
            self._ollama = OllamaBackend(
                model=cfg.ollama_model,
                host=cfg.ollama_host,
            )
            if self._ollama.is_available():
                self._active_backend = "ollama"
                logger.info(f"Fallback to Ollama: {cfg.ollama_model}")
                return

        # ─── NO BACKEND AVAILABLE ───
        logger.error(
            "No LLM backend available! "
            "Install Ollama (make setup-ollama) or provide a GGUF model."
        )
        self._active_backend = None

    @property
    def backend(self):
        """Get the active backend instance."""
        if self._active_backend == "ollama":
            return self._ollama
        elif self._active_backend == "llamacpp":
            return self._llamacpp
        return None

    @property
    def is_available(self) -> bool:
        """Check if any LLM backend is available."""
        return self._active_backend is not None

    @property
    def backend_name(self) -> str:
        """Get the name of the active backend."""
        return self._active_backend or "none"

    # ════════════════════════════════════════════════════════
    # UNIFIED CHAT INTERFACE
    # ════════════════════════════════════════════════════════

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        top_p: Optional[float] = None,
        repeat_penalty: Optional[float] = None,
        stop: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Send chat messages to the active LLM.
        
        Args:
            messages: [{"role": "system/user/assistant", "content": "..."}]
            temperature: Override default temperature
            max_tokens: Override default max tokens
        
        Returns:
            {"content": str, "model": str, "elapsed": float, ...}
        
        Raises:
            RuntimeError: If no backend is available
        """
        if not self.is_available:
            raise RuntimeError("No LLM backend available")

        cfg = settings.llm
        
        return self.backend.chat(
            messages=messages,
            temperature=temperature or cfg.temperature,
            max_tokens=max_tokens or cfg.max_tokens,
            top_p=top_p or cfg.top_p,
            repeat_penalty=repeat_penalty or cfg.repeat_penalty,
            stop=stop,
        )

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Generator[str, None, None]:
        """Stream chat response token by token."""
        if not self.is_available:
            raise RuntimeError("No LLM backend available")

        cfg = settings.llm

        yield from self.backend.chat_stream(
            messages=messages,
            temperature=temperature or cfg.temperature,
            max_tokens=max_tokens or cfg.max_tokens,
        )

    async def async_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stop: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Async chat."""
        if not self.is_available:
            raise RuntimeError("No LLM backend available")

        cfg = settings.llm

        if self._active_backend == "ollama" and self._ollama:
            return await self._ollama.async_chat(
                messages=messages,
                temperature=temperature or cfg.temperature,
                max_tokens=max_tokens or cfg.max_tokens,
                stop=stop,
            )
        else:
            # llama.cpp doesn't have native async, run in executor
            import asyncio
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None,
                lambda: self.chat(messages, temperature, max_tokens, stop=stop),
            )

    async def async_chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> AsyncGenerator[str, None]:
        """Async streaming chat."""
        if self._active_backend == "ollama" and self._ollama:
            async for chunk in self._ollama.async_chat_stream(
                messages=messages,
                temperature=temperature or settings.llm.temperature,
                max_tokens=max_tokens or settings.llm.max_tokens,
            ):
                yield chunk
        else:
            # Fallback: run sync stream in thread
            import asyncio
            loop = asyncio.get_event_loop()
            for chunk in await loop.run_in_executor(
                None,
                lambda: list(self.chat_stream(messages, temperature, max_tokens)),
            ):
                yield chunk

    # ════════════════════════════════════════════════════════
    # CONVENIENCE METHODS
    # ════════════════════════════════════════════════════════

    def quick_chat(
        self,
        user_input: str,
        system_prompt: str = "",
        conversation_history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        Simple one-shot chat. Returns just the response text.
        
        Args:
            user_input: What the user said
            system_prompt: System prompt (uses default if empty)
            conversation_history: Previous messages
        
        Returns:
            Response text string
        """
        if not system_prompt:
            system_prompt = self.prompts.system_prompt(
                user_name=settings.BRUNO_USER_NAME,
            )

        messages = self.prompts.format_chat_messages(
            system_prompt=system_prompt,
            conversation_history=conversation_history or [],
            user_input=user_input,
        )

        result = self.chat(messages)
        return result["content"]

    def classify(
        self,
        text: str,
        categories: List[str],
        system_prompt: str = "",
    ) -> str:
        """Classify text into one of the categories."""
        if not self.is_available:
            raise RuntimeError("No LLM backend available")
        return self.backend.classify(text, categories, system_prompt)

    def extract_json(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> Optional[Dict]:
        """Generate and parse JSON response."""
        if not self.is_available:
            raise RuntimeError("No LLM backend available")
        return self.backend.extract_json(
            prompt, system_prompt, temperature, max_tokens
        )

    def generate(
        self,
        prompt: str,
        system: str = "",
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        """Simple text generation."""
        if not self.is_available:
            raise RuntimeError("No LLM backend available")

        if self._active_backend == "ollama" and self._ollama:
            return self._ollama.generate(prompt, system, temperature, max_tokens)
        elif self._llamacpp:
            return self._llamacpp.generate(prompt, temperature, max_tokens)
        raise RuntimeError("No backend available")

    # ════════════════════════════════════════════════════════
    # MODEL MANAGEMENT
    # ════════════════════════════════════════════════════════

    def switch_model(self, model_name: str) -> bool:
        """
        Switch to a different model.
        Only works with Ollama backend.
        """
        if self._active_backend == "ollama" and self._ollama:
            old_model = self._ollama.model
            self._ollama.model = model_name
            if self._ollama.is_available():
                logger.info(f"Switched model: {old_model} → {model_name}")
                return True
            else:
                self._ollama.model = old_model
                logger.warning(f"Model '{model_name}' not available")
                return False
        return False

    def list_models(self) -> List[str]:
        """List available models."""
        if self._ollama:
            return self._ollama.list_models()
        return []

    def get_status(self) -> Dict[str, Any]:
        """Get current LLM status."""
        return {
            "backend": self._active_backend,
            "available": self.is_available,
            "model": (
                self._ollama.model
                if self._active_backend == "ollama" and self._ollama
                else self._llamacpp.model_path if self._llamacpp else "none"
            ),
            "available_models": self.list_models(),
        }

    # ════════════════════════════════════════════════════════
    # CLEANUP
    # ════════════════════════════════════════════════════════

    def close(self):
        """Close all backends."""
        if self._ollama:
            self._ollama.close()
        if self._llamacpp:
            self._llamacpp.close()
        logger.info("ModelManager closed")

    async def async_close(self):
        """Async close."""
        if self._ollama:
            await self._ollama.async_close()
        if self._llamacpp:
            self._llamacpp.close()

    def __del__(self):
        self.close()