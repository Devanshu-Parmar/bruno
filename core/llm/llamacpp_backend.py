"""
BRUNO — llama-cpp-python Backend
Fallback LLM when Ollama is not available.
Loads GGUF models directly via llama-cpp-python.
"""

import json
import time
from pathlib import Path
from typing import Optional, List, Dict, Any, Generator

from config.logging_config import get_logger

logger = get_logger("llm.llamacpp")


class LlamaCppBackend:
    """
    llama-cpp-python LLM backend.
    
    Loads GGUF quantized models directly.
    Used as fallback when Ollama is unavailable.
    """

    def __init__(
        self,
        model_path: str,
        n_ctx: int = 8192,
        n_threads: int = 4,
        n_gpu_layers: int = 0,
        verbose: bool = False,
    ):
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_threads = n_threads
        self.n_gpu_layers = n_gpu_layers
        self.verbose = verbose
        self._model = None
        self._is_loaded = False

        logger.info(f"LlamaCppBackend initialized: {model_path}")

    def _ensure_loaded(self):
        """Load the model if not already loaded."""
        if self._is_loaded and self._model is not None:
            return

        model_file = Path(self.model_path)
        if not model_file.exists():
            raise FileNotFoundError(
                f"Model file not found: {self.model_path}\n"
                f"Download a GGUF model and place it at this path."
            )

        try:
            from llama_cpp import Llama

            logger.info(f"Loading model: {self.model_path}")
            start = time.time()

            self._model = Llama(
                model_path=str(model_file),
                n_ctx=self.n_ctx,
                n_threads=self.n_threads,
                n_gpu_layers=self.n_gpu_layers,
                verbose=self.verbose,
                chat_format="llama-3",
            )

            elapsed = time.time() - start
            logger.info(f"Model loaded in {elapsed:.1f}s")
            self._is_loaded = True

        except ImportError:
            raise ImportError(
                "llama-cpp-python not installed. "
                "Install with: pip install llama-cpp-python"
            )
        except Exception as e:
            logger.error(f"Failed to load model: {e}")
            raise

    def is_available(self) -> bool:
        """Check if the model file exists and can be loaded."""
        model_file = Path(self.model_path)
        if not model_file.exists():
            return False

        try:
            import llama_cpp
            return True
        except ImportError:
            return False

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
        Chat completion using llama-cpp-python.
        Same interface as OllamaBackend.chat().
        """
        self._ensure_loaded()

        start_time = time.time()

        try:
            result = self._model.create_chat_completion(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                repeat_penalty=repeat_penalty,
                stop=stop or [],
            )

            elapsed = time.time() - start_time
            content = result["choices"][0]["message"]["content"]
            total_tokens = result.get("usage", {}).get("completion_tokens", 0)

            logger.debug(
                f"LlamaCpp chat: {total_tokens} tokens in {elapsed:.2f}s"
            )

            return {
                "content": content,
                "model": Path(self.model_path).stem,
                "eval_count": total_tokens,
                "elapsed": elapsed,
                "tokens_per_second": total_tokens / elapsed if elapsed > 0 else 0,
            }

        except Exception as e:
            logger.error(f"LlamaCpp chat error: {e}")
            raise

    def chat_stream(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 1024,
        top_p: float = 0.9,
        repeat_penalty: float = 1.1,
    ) -> Generator[str, None, None]:
        """Streaming chat — yields content chunks."""
        self._ensure_loaded()

        try:
            stream = self._model.create_chat_completion(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                top_p=top_p,
                repeat_penalty=repeat_penalty,
                stream=True,
            )

            for chunk in stream:
                delta = chunk["choices"][0].get("delta", {})
                content = delta.get("content", "")
                if content:
                    yield content

        except Exception as e:
            logger.error(f"LlamaCpp stream error: {e}")
            raise

    def generate(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 1024,
    ) -> str:
        """Simple text generation."""
        self._ensure_loaded()

        try:
            result = self._model(
                prompt,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return result["choices"][0]["text"]
        except Exception as e:
            logger.error(f"LlamaCpp generate error: {e}")
            raise

    def classify(
        self,
        text: str,
        categories: List[str],
        system_prompt: str = "",
    ) -> str:
        """Classify text into categories."""
        categories_str = ", ".join(categories)
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({
            "role": "user",
            "content": (
                f"Classify into ONE category ({categories_str}): "
                f"\"{text}\"\nReply with ONLY the category."
            ),
        })

        result = self.chat(messages=messages, temperature=0.1, max_tokens=20)
        classification = result["content"].strip().lower()

        for cat in categories:
            if cat.lower() in classification:
                return cat
        return classification

    def extract_json(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
        max_tokens: int = 1024,
    ) -> Optional[Dict]:
        """Generate and parse JSON response."""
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

        try:
            return json.loads(content)
        except json.JSONDecodeError:
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                try:
                    return json.loads(content[start:end])
                except json.JSONDecodeError:
                    pass
        return None

    def unload(self):
        """Unload the model from memory."""
        if self._model is not None:
            del self._model
            self._model = None
            self._is_loaded = False
            logger.info("LlamaCpp model unloaded")

    def close(self):
        """Alias for unload."""
        self.unload()

    def __del__(self):
        self.unload()