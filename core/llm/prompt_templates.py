"""
BRUNO — Prompt Template Engine
Jinja2-based prompt construction for all LLM interactions.
"""

import yaml
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

from jinja2 import Template, Environment, BaseLoader

from config.logging_config import get_logger

logger = get_logger("llm.prompts")

# ─── PROJECT ROOT ───
PROJECT_ROOT = Path(__file__).parent.parent.parent.resolve()


class PromptTemplates:
    """
    Manages all prompt templates for BRUNO.
    Loads from config/prompts.yaml and supports dynamic variable injection.
    """

    def __init__(self, prompts_file: Optional[str] = None):
        self._prompts: Dict[str, Any] = {}
        self._jinja_env = Environment(loader=BaseLoader())

        prompts_path = prompts_file or str(
            PROJECT_ROOT / "config" / "prompts.yaml"
        )

        self._load_prompts(prompts_path)
        logger.info("Prompt templates loaded")

    def _load_prompts(self, path: str):
        """Load prompts from YAML file."""
        try:
            with open(path, "r") as f:
                self._prompts = yaml.safe_load(f) or {}
        except FileNotFoundError:
            logger.warning(f"Prompts file not found: {path}. Using defaults.")
            self._prompts = {}
        except Exception as e:
            logger.error(f"Error loading prompts: {e}")
            self._prompts = {}

    def _render(self, template_str: str, **kwargs) -> str:
        """Render a Jinja2 template string with variables."""
        try:
            template = self._jinja_env.from_string(template_str)
            return template.render(**kwargs)
        except Exception as e:
            logger.error(f"Template render error: {e}")
            # Return with basic string replacement as fallback
            result = template_str
            for key, value in kwargs.items():
                result = result.replace(f"{{{key}}}", str(value))
                result = result.replace(f"{{{{{key}}}}}", str(value))
            return result

    # ════════════════════════════════════════════════════════
    # CORE PROMPTS
    # ════════════════════════════════════════════════════════

    def system_prompt(
        self,
        user_name: str = "Boss",
        current_time: Optional[str] = None,
        user_profile: str = "",
        available_tools: str = "",
        relevant_memories: str = "",
    ) -> str:
        """Build the main system prompt with all context injected."""

        if current_time is None:
            current_time = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")

        base_prompt = self._prompts.get("system_prompt", self._default_system_prompt())

        # Build full system prompt with context sections
        sections = [base_prompt.replace("{user_name}", user_name)]

        sections.append(f"\nCURRENT TIME: {current_time}")

        if user_profile:
            sections.append(f"\nUSER PROFILE:\n{user_profile}")

        if available_tools:
            sections.append(f"\nAVAILABLE TOOLS:\n{available_tools}")

        if relevant_memories:
            sections.append(
                f"\nRELEVANT MEMORIES FROM PAST CONVERSATIONS:\n{relevant_memories}"
            )

        return "\n".join(sections)

    def planning_prompt(
        self,
        user_input: str,
        available_tools: str,
        context: str = "",
    ) -> str:
        """Build the planning/tool-selection prompt."""
        template = self._prompts.get("planning_prompt", self._default_planning_prompt())
        return self._render(
            template,
            user_input=user_input,
            available_tools=available_tools,
            context=context,
        )

    def intent_prompt(self, user_input: str) -> str:
        """Build the intent classification prompt."""
        template = self._prompts.get("intent_prompt", self._default_intent_prompt())
        return self._render(template, user_input=user_input)

    def summary_prompt(self, conversation: str) -> str:
        """Build the conversation summary prompt."""
        template = self._prompts.get("summary_prompt", "")
        if not template:
            template = (
                "Summarize this conversation concisely (2-3 sentences):\n\n"
                "{conversation}"
            )
        return self._render(template, conversation=conversation)

    def memory_extraction_prompt(self, conversation: str) -> str:
        """Build the memory/fact extraction prompt."""
        template = self._prompts.get("memory_extraction_prompt", "")
        if not template:
            template = (
                "Extract important facts about the user from this conversation. "
                "Return as JSON with 'facts' array. Each fact has: "
                "category, key, value, confidence.\n\n"
                "Conversation:\n{conversation}"
            )
        return self._render(template, conversation=conversation)

    def mood_adjustment_prompt(
        self, mood: str, confidence: float
    ) -> str:
        """Build mood-aware response adjustment prompt."""
        template = self._prompts.get("mood_prompt", "")
        if not template:
            return f"The user seems {mood} (confidence: {confidence:.0%}). Adjust your tone accordingly."
        return self._render(template, mood=mood, confidence=f"{confidence:.0%}")

    def error_recovery_prompt(
        self,
        tool_name: str,
        action: str,
        error_message: str,
    ) -> str:
        """Build error recovery prompt."""
        template = self._prompts.get("error_recovery_prompt", "")
        if not template:
            template = (
                "The tool '{tool_name}' failed while doing '{action}'. "
                "Error: {error_message}. "
                "Explain naturally what happened and suggest alternatives."
            )
        return self._render(
            template,
            tool_name=tool_name,
            action=action,
            error_message=error_message,
        )

    def clarification_prompt(
        self, user_input: str, ambiguity: str
    ) -> str:
        """Build clarification question prompt."""
        template = self._prompts.get("clarification_prompt", "")
        if not template:
            template = (
                "The user said: \"{user_input}\"\n"
                "This is ambiguous because: {ambiguity}\n"
                "Ask ONE clear clarifying question."
            )
        return self._render(
            template, user_input=user_input, ambiguity=ambiguity
        )

    def proactive_prompt(
        self,
        current_time: str,
        events: str = "",
        user_profile: str = "",
        recent_activity: str = "",
    ) -> str:
        """Build proactive suggestion prompt."""
        template = self._prompts.get("proactive_prompt", "")
        if not template:
            template = (
                "Based on the context, should you proactively suggest anything?\n"
                "Time: {current_time}\nEvents: {events}\n"
                "Profile: {user_profile}\nRecent: {recent_activity}\n"
                "Respond with JSON: should_suggest, suggestion, priority, action"
            )
        return self._render(
            template,
            current_time=current_time,
            events=events,
            user_profile=user_profile,
            recent_activity=recent_activity,
        )

    # ════════════════════════════════════════════════════════
    # GREETING
    # ════════════════════════════════════════════════════════

    def get_greeting(self, user_name: str = "Boss") -> str:
        """Get a time-appropriate greeting."""
        import random

        hour = datetime.now().hour
        greetings = self._prompts.get("greetings", {})

        if 5 <= hour < 12:
            options = greetings.get("morning", ["Good morning, {user_name}!"])
        elif 12 <= hour < 17:
            options = greetings.get("afternoon", ["Good afternoon, {user_name}."])
        elif 17 <= hour < 21:
            options = greetings.get("evening", ["Good evening, {user_name}."])
        else:
            options = greetings.get("night", ["Hey {user_name}, still up?"])

        greeting = random.choice(options)
        return greeting.replace("{user_name}", user_name)

    # ════════════════════════════════════════════════════════
    # CONFIRMATION TEMPLATES
    # ════════════════════════════════════════════════════════

    def confirmation(self, action_type: str, **kwargs) -> str:
        """Get a confirmation message for an action."""
        confirmations = self._prompts.get("confirmations", {})
        template = confirmations.get(
            action_type,
            confirmations.get("generic_confirm", "Should I go ahead?"),
        )
        return self._render(template, **kwargs)

    # ════════════════════════════════════════════════════════
    # MESSAGE FORMATTING
    # ════════════════════════════════════════════════════════

    def format_chat_messages(
        self,
        system_prompt: str,
        conversation_history: List[Dict[str, str]],
        user_input: str,
    ) -> List[Dict[str, str]]:
        """
        Format the full message list for LLM chat.
        
        Args:
            system_prompt: The system prompt
            conversation_history: Previous messages [{"role": ..., "content": ...}]
            user_input: Current user message
        
        Returns:
            Properly formatted messages list
        """
        messages = [{"role": "system", "content": system_prompt}]

        # Add conversation history
        for msg in conversation_history:
            messages.append({
                "role": msg.get("role", "user"),
                "content": msg.get("content", ""),
            })

        # Add current user input
        messages.append({"role": "user", "content": user_input})

        return messages

    # ════════════════════════════════════════════════════════
    # DEFAULT PROMPTS (fallback if YAML missing)
    # ════════════════════════════════════════════════════════

    @staticmethod
    def _default_system_prompt() -> str:
        return (
            "You are Bruno, a helpful personal AI assistant. "
            "Be concise, natural, and helpful. "
            "Address the user as {user_name}."
        )

    @staticmethod
    def _default_planning_prompt() -> str:
        return (
            "Create an execution plan for this request.\n"
            "Available tools: {available_tools}\n"
            "Request: {user_input}\n"
            "Context: {context}\n"
            "Respond in JSON with: intent, requires_confirmation, steps[], "
            "response_template"
        )

    @staticmethod
    def _default_intent_prompt() -> str:
        return (
            "Classify into ONE category (weather, email, calendar, reminder, "
            "contacts, document, news, calculate, code, recipe, entertainment, "
            "fun, maps, travel, music, fitness, birthday, whatsapp, system, "
            "conversation, memory, proactive):\n"
            "\"{user_input}\"\n"
            "Reply with ONLY the category."
        )