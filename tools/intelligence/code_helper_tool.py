"""
BRUNO — Code Helper Tool
Uses local LLM to write, explain, debug, review, optimize, and convert code.
Supports all programming languages.
"""

from typing import Dict, Any

from tools.base_tool import BaseTool


class CodeHelperTool(BaseTool):
    name = "code_helper"
    description = "Help write, explain, debug, review, optimize, and convert code in any programming language."
    category = "intelligence"
    requires_internet = False
    actions = {
        "write_code": "Generate code from a description",
        "explain_code": "Explain what code does line by line",
        "debug_code": "Find bugs and suggest fixes",
        "review_code": "Review code for best practices and improvements",
        "optimize_code": "Optimize code for performance",
        "convert_code": "Convert code from one language to another",
        "write_regex": "Generate a regex pattern from description",
        "write_sql": "Generate SQL queries from natural language",
        "write_test": "Generate unit tests for code",
        "explain_error": "Explain an error message and suggest fix",
    }

    def __init__(self):
        super().__init__()
        self._llm = None

    async def initialize(self):
        """Initialize LLM connection."""
        try:
            from core.llm.model_manager import ModelManager
            self._llm = ModelManager()
        except Exception as e:
            self.logger.warning(f"Code helper LLM init failed: {e}")
        self._initialized = True

    def _check_llm(self) -> bool:
        """Check if LLM is available."""
        return self._llm is not None and self._llm.is_available

    def _ask_llm(self, system: str, user: str, temperature: float = 0.3, max_tokens: int = 1024) -> str:
        """Helper to call LLM with standard error handling."""
        if not self._check_llm():
            return "❌ LLM not available. Make sure Ollama is running."

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        result = self._llm.chat(messages=messages, temperature=temperature, max_tokens=max_tokens)
        return result.get("content", "No response from LLM.")

    def write_code(self, query: str = "", language: str = "", **kwargs) -> Dict[str, Any]:
        """Generate code from natural language description."""
        if not query:
            return {"formatted": "What code should I write? Describe what you need."}

        # Try to detect language from query
        if not language:
            language = self._detect_language(query)

        lang_hint = f" in {language}" if language else ""

        system = (
            f"You are an expert programmer. Write clean, well-commented, production-ready code{lang_hint}. "
            f"Include brief comments explaining key parts. "
            f"If the request is ambiguous, make reasonable assumptions and note them."
        )
        user = f"Write code for: {query}"

        response = self._ask_llm(system, user, max_tokens=1500)
        return {
            "code": response,
            "language": language or "auto-detected",
            "formatted": f"💻 Here's your code{lang_hint}:\n\n{response}",
        }

    def explain_code(self, query: str = "", code: str = "", **kwargs) -> Dict[str, Any]:
        """Explain what code does in plain English."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code you want me to explain."}

        system = (
            "You are a patient coding teacher. Explain the code clearly:\n"
            "1. What the code does overall (1-2 sentences)\n"
            "2. Walk through key sections step by step\n"
            "3. Note any important patterns, algorithms, or concepts used\n"
            "Keep it concise but thorough."
        )
        user = f"Explain this code:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.4)
        return {"explanation": response, "formatted": f"📖 Code Explanation:\n\n{response}"}

    def debug_code(self, query: str = "", code: str = "", error: str = "", **kwargs) -> Dict[str, Any]:
        """Find bugs and suggest fixes."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code you want me to debug."}

        error_context = f"\n\nError message: {error}" if error else ""

        system = (
            "You are an expert debugger. Analyze the code and:\n"
            "1. Identify all bugs and issues\n"
            "2. Explain WHY each bug occurs\n"
            "3. Provide the FIXED code\n"
            "4. Add prevention tips\n"
            "Be specific — point to exact lines/logic that's wrong."
        )
        user = f"Debug this code:{error_context}\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.3)
        return {"debug_result": response, "formatted": f"🐛 Debug Analysis:\n\n{response}"}

    def review_code(self, query: str = "", code: str = "", **kwargs) -> Dict[str, Any]:
        """Review code for quality, best practices, and improvements."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code you want me to review."}

        system = (
            "You are a senior code reviewer. Review the code for:\n"
            "1. ✅ What's done well\n"
            "2. ⚠️ Potential issues (bugs, edge cases, security)\n"
            "3. 💡 Suggestions for improvement\n"
            "4. 📏 Code style and best practices\n"
            "5. 🚀 Performance considerations\n"
            "Give a rating out of 10 at the end."
        )
        user = f"Review this code:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.4)
        return {"review": response, "formatted": f"📋 Code Review:\n\n{response}"}

    def optimize_code(self, query: str = "", code: str = "", **kwargs) -> Dict[str, Any]:
        """Optimize code for performance."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code you want me to optimize."}

        system = (
            "You are a performance optimization expert. Analyze the code and:\n"
            "1. Identify performance bottlenecks\n"
            "2. Suggest optimizations with explanations\n"
            "3. Provide the optimized version\n"
            "4. Estimate the improvement (e.g., O(n²) → O(n log n))\n"
            "Focus on algorithmic improvements, not micro-optimizations."
        )
        user = f"Optimize this code:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.3)
        return {"optimized": response, "formatted": f"⚡ Optimization:\n\n{response}"}

    def convert_code(self, query: str = "", code: str = "", target_language: str = "", **kwargs) -> Dict[str, Any]:
        """Convert code from one language to another."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code and tell me which language to convert to."}

        if not target_language:
            # Try to extract from query
            target_language = self._extract_target_language(text)

        system = (
            f"You are a polyglot programmer. Convert the given code to {target_language or 'the requested language'}. "
            f"Maintain the same functionality. Use idiomatic patterns for the target language. "
            f"Add comments noting any significant differences."
        )
        user = f"Convert this code to {target_language}:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.3)
        return {
            "converted": response,
            "target_language": target_language,
            "formatted": f"🔄 Converted to {target_language}:\n\n{response}",
        }

    def write_regex(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Generate regex patterns from natural language."""
        if not query:
            return {"formatted": "Describe what pattern you need to match."}

        system = (
            "You are a regex expert. Given a description:\n"
            "1. Provide the regex pattern\n"
            "2. Explain each part of the pattern\n"
            "3. Give 3 example matches and 2 non-matches\n"
            "4. Provide code to use it in Python\n"
            "Use the simplest pattern that works."
        )
        user = f"Create a regex for: {query}"

        response = self._ask_llm(system, user, temperature=0.2)
        return {"regex": response, "formatted": f"🔍 Regex Pattern:\n\n{response}"}

    def write_sql(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Generate SQL queries from natural language."""
        if not query:
            return {"formatted": "Describe the data you want to query."}

        system = (
            "You are a SQL expert. Generate a SQL query from the description. "
            "Provide:\n"
            "1. The SQL query (standard SQL, note any dialect-specific parts)\n"
            "2. Brief explanation of what it does\n"
            "3. Any assumptions about table structure\n"
            "Use clear aliases and formatting."
        )
        user = f"Write SQL for: {query}"

        response = self._ask_llm(system, user, temperature=0.2)
        return {"sql": response, "formatted": f"🗄️ SQL Query:\n\n{response}"}

    def write_test(self, query: str = "", code: str = "", **kwargs) -> Dict[str, Any]:
        """Generate unit tests for code."""
        text = code or query
        if not text:
            return {"formatted": "Paste the code you want tests for."}

        system = (
            "You are a testing expert. Write comprehensive unit tests:\n"
            "1. Test normal/happy path cases\n"
            "2. Test edge cases\n"
            "3. Test error handling\n"
            "4. Use pytest style (or appropriate framework)\n"
            "5. Add clear test names that describe what's being tested"
        )
        user = f"Write unit tests for:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.3)
        return {"tests": response, "formatted": f"🧪 Unit Tests:\n\n{response}"}

    def explain_error(self, query: str = "", error: str = "", **kwargs) -> Dict[str, Any]:
        """Explain an error message and suggest fixes."""
        text = error or query
        if not text:
            return {"formatted": "Paste the error message you're seeing."}

        system = (
            "You are a debugging expert. Given an error message:\n"
            "1. Explain what the error means in plain English\n"
            "2. List the most common causes (top 3)\n"
            "3. Provide specific fixes for each cause\n"
            "4. Show example code that would fix it\n"
            "Be concise and practical."
        )
        user = f"Explain this error and how to fix it:\n\n{text}"

        response = self._ask_llm(system, user, temperature=0.3)
        return {"explanation": response, "formatted": f"❗ Error Explanation:\n\n{response}"}

    def _detect_language(self, text: str) -> str:
        """Try to detect programming language from the query."""
        text_lower = text.lower()
        languages = {
            "python": ["python", "py", "django", "flask", "pandas", "numpy"],
            "javascript": ["javascript", "js", "node", "react", "vue", "angular", "express"],
            "typescript": ["typescript", "ts"],
            "java": ["java", "spring", "maven", "gradle"],
            "c++": ["c++", "cpp", "stl"],
            "c#": ["c#", "csharp", "dotnet", ".net", "unity"],
            "go": ["golang", "go lang"],
            "rust": ["rust", "cargo"],
            "ruby": ["ruby", "rails"],
            "php": ["php", "laravel"],
            "swift": ["swift", "ios", "xcode"],
            "kotlin": ["kotlin", "android"],
            "sql": ["sql", "query", "database", "select", "insert"],
            "html": ["html", "webpage", "web page"],
            "css": ["css", "style", "flexbox", "grid"],
            "bash": ["bash", "shell", "terminal", "command line"],
            "r": ["r language", "r programming", "ggplot", "tidyverse"],
        }

        for lang, keywords in languages.items():
            if any(kw in text_lower for kw in keywords):
                return lang

        return "python"  # Default

    def _extract_target_language(self, text: str) -> str:
        """Extract target language from conversion request."""
        text_lower = text.lower()
        for word in ["to python", "to javascript", "to java", "to c++",
                     "to typescript", "to go", "to rust", "to ruby",
                     "to php", "to c#", "to kotlin", "to swift"]:
            if word in text_lower:
                return word.replace("to ", "")
        return "python"