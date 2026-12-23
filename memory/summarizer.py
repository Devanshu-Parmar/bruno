"""
BRUNO — Conversation Summarizer
Compresses long conversations into concise summaries.
Also extracts user facts for profile building.
"""

import json
from typing import Optional, List, Dict, Any

from config.logging_config import get_logger

logger = get_logger("memory.summarizer")


class Summarizer:
    """
    Summarizes conversations and extracts user facts.
    
    Uses the local LLM to:
    1. Summarize conversation for long-term storage
    2. Extract key facts about the user
    3. Identify topics discussed
    """

    def __init__(self, model_manager):
        """
        Args:
            model_manager: ModelManager instance for LLM calls
        """
        self.llm = model_manager
        logger.info("Summarizer initialized")

    async def summarize_conversation(
        self, conversation: str
    ) -> Dict[str, Any]:
        """
        Summarize a conversation.
        
        Args:
            conversation: Full conversation text
        
        Returns:
            {
                "summary": str,
                "topics": [str],
                "key_points": [str],
                "actions_taken": [str]
            }
        """
        if not conversation.strip():
            return {
                "summary": "",
                "topics": [],
                "key_points": [],
                "actions_taken": [],
            }

        prompt = self.llm.prompts.summary_prompt(conversation=conversation)

        # First, get the summary
        summary_result = self._generate_summary(prompt)

        # Then, extract structured info
        structured = self._extract_structured_summary(conversation)

        return {
            "summary": summary_result,
            "topics": structured.get("topics", []),
            "key_points": structured.get("key_points", []),
            "actions_taken": structured.get("actions_taken", []),
        }

    def _generate_summary(self, prompt: str) -> str:
        """Generate a text summary using LLM."""
        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are a conversation summarizer. "
                        "Write concise summaries in 2-4 sentences. "
                        "Focus on key topics, decisions, and action items."
                    ),
                },
                {"role": "user", "content": prompt},
            ]

            result = self.llm.chat(
                messages=messages,
                temperature=0.3,
                max_tokens=256,
            )
            return result["content"].strip()

        except Exception as e:
            logger.error(f"Summary generation error: {e}")
            return "Conversation summary unavailable."

    def _extract_structured_summary(
        self, conversation: str
    ) -> Dict[str, Any]:
        """Extract structured data from conversation."""
        prompt = (
            "Extract from this conversation:\n"
            "1. Topics discussed (list of keywords)\n"
            "2. Key points or decisions\n"
            "3. Actions taken by the assistant\n\n"
            "Respond in JSON:\n"
            '{"topics": [...], "key_points": [...], "actions_taken": [...]}\n\n'
            f"Conversation:\n{conversation}"
        )

        try:
            result = self.llm.extract_json(
                prompt=prompt,
                temperature=0.2,
                max_tokens=256,
            )
            if result:
                return result
        except Exception as e:
            logger.error(f"Structured extraction error: {e}")

        return {"topics": [], "key_points": [], "actions_taken": []}

    async def extract_user_facts(
        self, conversation: str
    ) -> List[Dict[str, Any]]:
        """
        Extract facts about the user from a conversation.
        
        Returns:
            List of facts: [{"category": str, "key": str, "value": str, "confidence": float}]
        """
        if not conversation.strip():
            return []

        prompt = self.llm.prompts.memory_extraction_prompt(
            conversation=conversation
        )

        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You extract factual information about the user from conversations. "
                        "Only extract FACTS, not opinions or transient data. "
                        "Respond in JSON format with a 'facts' array."
                    ),
                },
                {"role": "user", "content": prompt},
            ]

            result = self.llm.chat(
                messages=messages,
                temperature=0.2,
                max_tokens=512,
            )

            content = result["content"].strip()
            parsed = self._parse_facts(content)

            if parsed:
                logger.info(f"Extracted {len(parsed)} user facts")
                return parsed

        except Exception as e:
            logger.error(f"Fact extraction error: {e}")

        return []

    def _parse_facts(self, content: str) -> List[Dict[str, Any]]:
        """Parse facts JSON from LLM response."""
        # Try direct JSON parse
        try:
            data = json.loads(content)
            return data.get("facts", []) if isinstance(data, dict) else data
        except json.JSONDecodeError:
            pass

        # Try extracting JSON
        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            try:
                data = json.loads(content[start:end])
                return data.get("facts", [])
            except json.JSONDecodeError:
                pass

        # Try array
        start = content.find("[")
        end = content.rfind("]") + 1
        if start != -1 and end > start:
            try:
                return json.loads(content[start:end])
            except json.JSONDecodeError:
                pass

        return []

    async def rate_importance(
        self,
        user_input: str,
        assistant_response: str,
        intent: str = "",
    ) -> float:
        """
        Rate the importance of an interaction (0-1).
        Used to decide whether to store in long-term memory.
        
        Higher importance for:
        - Personal information shared
        - Decisions made
        - Actions taken
        - New preferences expressed
        
        Lower importance for:
        - Simple greetings
        - Weather checks
        - Basic questions
        """
        # Fast heuristic first
        low_importance_intents = {
            "conversation", "fun", "calculate", "weather", "news"
        }
        if intent in low_importance_intents:
            return 0.2

        high_importance_intents = {
            "calendar", "email", "reminder", "travel", "birthday"
        }
        if intent in high_importance_intents:
            return 0.7

        # Check for personal info indicators
        personal_keywords = [
            "my name", "i live", "i work", "i like", "i love",
            "my birthday", "i prefer", "my favorite", "i usually",
            "my wife", "my husband", "my family", "my friend",
            "remind me", "remember", "don't forget",
        ]

        input_lower = user_input.lower()
        for kw in personal_keywords:
            if kw in input_lower:
                return 0.8

        # Default medium importance
        return 0.5