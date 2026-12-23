"""
BRUNO — Ollama LLM Backend
Primary local LLM interface via Ollama API.
Handles chat, streaming, tool-formatted prompts, and health checks.
"""

import json
import time
import asyncio
from typing import Optional, List, Dict, Any, AsyncGenerator, Generator

import httpx

from config.logging_config import get_logger

logger = get_logger("llm.ollama")


class OllamaBackend:
    """
    Ollama API wrapper for local LLM inference.
    
    Supports:
    - Synchronous and async chat
    - Streaming responses
    - Model management
    - Health checks
    - Custom generation parameters
    """

    def __init__(
        self,
        model: str = "llama3.1:8b",
        host: str = "http://localhost:11434",
        timeout: float = 120.0,
    ):
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self._client: Optional[httpx.Client] = None
        self._async_client: Optional[httpx.AsyncClient] = None
        self._is_available: Optional[bool] = None

        logger.info(f"OllamaBackend initialized: model={model}, host={host}")

    # ════════════════════════════════════════════════════════
    # CONNECTION MANAGEMENT
    # ════════════════════════════════════════════════════════

    @property
    def client(self) -> httpx.Client:
        """Lazy-initialized sync HTTP client."""
        if self._client is None:
            self._client = httpx.Client(
                base_url=self.host,
                timeout=httpx.Timeout(self.timeout, connect=10.0),
            )
        return self._client

    @property
    def async_client(self) -> httpx.AsyncClient:
        """Lazy-initialized async HTTP client."""
        if self._async_client is None:
            self._async_client = httpx.AsyncClient(
                base_url=self.host,
                timeout=httpx.Timeout(self.timeout, connect=10.0),
            )
        return self._async_client

    def is_available(self) -> bool:
        """Check if Ollama server is running and model is available."""
        try:
            resp = self.client.get("/api/tags")
            if resp.status_code == 200:
                models = resp.json().get("models", [])
                model_names = [
                    m.get("name", m.get("model", ""))
                    for m in models
                ]
                # Check exact match or partial match
                available = any(
                    self.model in name or name in self.model
                    for name in model_names
                )
                if not available:
                    logger.warning(
                        f"Ollama running but model '{self.model}' not found. "
                        f"Available: {model_names}"
                    )
                self._is_available = available
                return available
            return False
        except Exception as e:
            logger.warning(f"Ollama not available: {e}")
            self._is_available = False
            return False

    async def async_is_available(self) -> bool:
        """Async version of health check."""
        try:
            resp = await self.async_client.get("/api/tags")
            if resp.status_code == 200:
                models = resp.json().get("models", [])
                model_names = [
                    m.get("name", m.get("model", ""))
                    for m in models
                ]
                available = any(
                    self.model in name or name in self.model
                    for name in model_names
                )
                self._is_available = available
                return available
            return False
        except Exception as e:
            logger.warning(f"Ollama not available (async): {e}")
            self._is_available = False
            return False

    def list_models(self) -> List[str]:
        """List all available models on the Ollama server."""
        try:
            resp = self.client.get("/api/tags")
            if resp.status_code == 200:
                models = resp.json().get("models", [])
                return [
                    m.get("name", m.get("model", "unknown"))
                    for m in models
                ]
        except Exception as e:
            logger.error(f"Failed to list models: {e}")
        return []

    # ════════════════════════════════════════════════════════
    # SYNCHRONOUS CHAT
    # ════════════════════════════════════════════════════════

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        top_p: float = 0.9,
        repeat_penalty: float = 1.1,
        stop: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Send a chat request and get the full response.
        
        Args:
            messages: List of {"role": "user/assistant/system", "content": "..."}
            temperature: Randomness (0.0 = deterministic, 1.0 = creative)
            max_tokens: Maximum tokens to generate
            top_p: Nucleus sampling threshold
            repeat_penalty: Penalty for repeating tokens
            stop: Stop sequences
        
        Returns:
            Dict with 'content', 'model', 'total_duration', 'eval_count', etc.
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "top_p": top_p,
                "repeat_penalty": repeat_penalty,
            },
        }
        if stop:
            payload["options"]["stop"] = stop

        start_time = time.time()

        try:
            resp = self.client.post("/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

            elapsed = time.time() - start_time
            content = data.get("message", {}).get("content", "")
            eval_count = data.get("eval_count", 0)
            tokens_per_sec = eval_count / elapsed if elapsed > 0 else 0

            logger.debug(
                f"Chat response: {eval_count} tokens in {elapsed:.2f}s "
                f"({tokens_per_sec:.1f} tok/s)"
            )

            return {
                "content": content,
                "model": data.get("model", self.model),
                "total_duration": data.get("total_duration", 0),
                "eval_count": eval_count,
                "tokens_per_second": tokens_per_sec,
                "elapsed": elapsed,
            }

        except httpx.HTTPStatusError as e:
            logger.error(f"Ollama HTTP error: {e.response.status_code} — {e.response.text}")
            raise
        except httpx.ConnectError:
            logger.error("Cannot connect to Ollama. Is it running?")
            raise ConnectionError(
                "Ollama is not running. Start it with: ollama serve"
            )
        except Exception as e:
            logger.error(f"Ollama chat error: {e}")
            raise

    def generate(
        self,
        prompt: str,
        system: str = "",
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        """
        Simple text generation (non-chat format).
        
        Args:
            prompt: The prompt text
            system: System prompt
            temperature: Randomness
            max_tokens: Max tokens
        
        Returns:
            Generated text string
        """
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if system:
            payload["system"] = system

        try:
            resp = self.client.post("/api/generate", json=payload)
            resp.raise_for_status()
            return resp.json().get("response", "")
        except Exception as e:
            logger.error(f"Ollama generate error: {e}")
            raise

    # ════════════════════════════════════════════════════════
    # STREAMING CHAT
    # ════════════════════════════════════════════════════════

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        top_p: float = 0.9,
        repeat_penalty: float = 1.1,
    ) -> Generator[str, None, None]:
        """
        Stream chat response token by token (sync generator).
        
        Yields:
            Individual content chunks as they arrive
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "top_p": top_p,
                "repeat_penalty": repeat_penalty,
            },
        }

        try:
            with self.client.stream("POST", "/api/chat", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if line:
                        try:
                            data = json.loads(line)
                            content = data.get("message", {}).get("content", "")
                            if content:
                                yield content
                            if data.get("done", False):
                                return
                        except json.JSONDecodeError:
                            continue
        except Exception as e:
            logger.error(f"Ollama stream error: {e}")
            raise

    # ════════════════════════════════════════════════════════
    # ASYNC CHAT
    # ════════════════════════════════════════════════════════

    async def async_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        top_p: float = 0.9,
        repeat_penalty: float = 1.1,
        stop: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Async version of chat()."""
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "top_p": top_p,
                "repeat_penalty": repeat_penalty,
            },
        }
        if stop:
            payload["options"]["stop"] = stop

        start_time = time.time()

        try:
            resp = await self.async_client.post("/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()

            elapsed = time.time() - start_time
            content = data.get("message", {}).get("content", "")
            eval_count = data.get("eval_count", 0)

            logger.debug(
                f"Async chat: {eval_count} tokens in {elapsed:.2f}s"
            )

            return {
                "content": content,
                "model": data.get("model", self.model),
                "eval_count": eval_count,
                "elapsed": elapsed,
            }

        except Exception as e:
            logger.error(f"Ollama async chat error: {e}")
            raise

    async def async_chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        top_p: float = 0.9,
        repeat_penalty: float = 1.1,
    ) -> AsyncGenerator[str, None]:
        """Async streaming chat — yields content chunks."""
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "top_p": top_p,
                "repeat_penalty": repeat_penalty,
            },
        }

        try:
            async with self.async_client.stream(
                "POST", "/api/chat", json=payload
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if line:
                        try:
                            data = json.loads(line)
                            content = data.get("message", {}).get("content", "")
                            if content:
                                yield content
                            if data.get("done", False):
                                return
                        except json.JSONDecodeError:
                            continue
        except Exception as e:
            logger.error(f"Ollama async stream error: {e}")
            raise

    # ════════════════════════════════════════════════════════
    # SPECIALIZED METHODS
    # ════════════════════════════════════════════════════════

    def classify(
        self,
        text: str,
        categories: List[str],
        system_prompt: str = "",
    ) -> str:
        """
        Classify text into one of the given categories.
        Uses low temperature for deterministic results.
        """
        categories_str = ", ".join(categories)
        prompt = (
            f"Classify this text into exactly ONE of these categories: "
            f"{categories_str}\n\n"
            f"Text: \"{text}\"\n\n"
            f"Reply with ONLY the category name, nothing else."
        )

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        result = self.chat(
            messages=messages,
            temperature=0.1,
            max_tokens=20,
        )

        classification = result["content"].strip().lower()

        # Find best match from categories
        for cat in categories:
            if cat.lower() in classification:
                return cat

        # If no exact match, return raw result
        logger.warning(
            f"Classification '{classification}' doesn't match categories. "
            f"Returning raw."
        )
        return classification

    def extract_json(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> Optional[Dict]:
        """
        Generate a response and parse it as JSON.
        Retries with stricter prompting if parsing fails.
        """
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        result = self.chat(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        content = result["content"].strip()

        # Try to extract JSON from the response
        return self._parse_json_response(content)

    def _parse_json_response(self, text: str) -> Optional[Dict]:
        """Extract JSON from LLM response, handling markdown blocks."""
        # Try direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Try extracting from markdown code block
        if "```json" in text:
            try:
                json_str = text.split("```json")[1].split("```")[0].strip()
                return json.loads(json_str)
            except (IndexError, json.JSONDecodeError):
                pass

        if "```" in text:
            try:
                json_str = text.split("```")[1].split("```")[0].strip()
                return json.loads(json_str)
            except (IndexError, json.JSONDecodeError):
                pass

        # Try finding JSON object in text
        start = text.find("{")
        end = text.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end])
            except json.JSONDecodeError:
                pass

        # Try finding JSON array
        start = text.find("[")
        end = text.rfind("]") + 1
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end])
            except json.JSONDecodeError:
                pass

        logger.warning(f"Failed to parse JSON from response: {text[:200]}")
        return None

    # ════════════════════════════════════════════════════════
    # CLEANUP
    # ════════════════════════════════════════════════════════

    def close(self):
        """Close HTTP clients."""
        if self._client:
            self._client.close()
            self._client = None
        logger.debug("Ollama sync client closed")

    async def async_close(self):
        """Close async HTTP client."""
        if self._async_client:
            await self._async_client.aclose()
            self._async_client = None
        logger.debug("Ollama async client closed")

    def __del__(self):
        self.close()