"""
BRUNO — Recipe Tool
Recipe suggestions, meal planning, and cooking help using local LLM.
"""

from typing import Dict, Any

from tools.base_tool import BaseTool


class RecipeTool(BaseTool):
    name = "recipe"
    description = "Find recipes, suggest meals by ingredients, plan meals, and get cooking tips."
    category = "intelligence"
    requires_internet = False
    actions = {
        "find_recipe": "Find a recipe for a specific dish",
        "suggest_by_ingredients": "Suggest recipes from available ingredients",
        "meal_plan": "Create a meal plan for the day/week",
        "quick_recipe": "Suggest a quick recipe (under 15-30 minutes)",
        "healthy_recipe": "Suggest a healthy recipe",
        "cuisine_recipe": "Suggest recipes from a specific cuisine",
        "cooking_tip": "Get cooking tips and techniques",
        "substitute": "Find ingredient substitutes",
        "nutrition_info": "Get approximate nutrition info for a dish",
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
            self.logger.warning(f"Recipe tool LLM init failed: {e}")
        self._initialized = True

    def _check_llm(self) -> bool:
        return self._llm is not None and self._llm.is_available

    def _ask_llm(self, system: str, user: str, temperature: float = 0.7, max_tokens: int = 800) -> str:
        if not self._check_llm():
            return "❌ LLM not available. Make sure Ollama is running."
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        result = self._llm.chat(messages=messages, temperature=temperature, max_tokens=max_tokens)
        return result.get("content", "No response from LLM.")

    def find_recipe(self, query: str = "", dish: str = "", **kwargs) -> Dict[str, Any]:
        """Find a recipe for a specific dish."""
        dish_name = dish or query
        if not dish_name:
            return {"formatted": "What dish would you like a recipe for?"}

        system = (
            "You are an expert chef. Provide a complete recipe with:\n"
            "1. 📋 **Ingredients** — exact quantities\n"
            "2. 👨‍🍳 **Instructions** — numbered steps\n"
            "3. ⏱️ **Prep time** and **Cook time**\n"
            "4. 🍽️ **Servings**\n"
            "5. 💡 **Tips** — one or two pro tips\n"
            "Keep it practical and achievable for a home cook."
        )
        user = f"Give me a recipe for: {dish_name}"

        response = self._ask_llm(system, user)
        return {"recipe": response, "dish": dish_name, "formatted": f"🍳 Recipe: {dish_name}\n\n{response}"}

    def suggest_by_ingredients(self, query: str = "", ingredients: str = "", **kwargs) -> Dict[str, Any]:
        """Suggest recipes from available ingredients."""
        ing = ingredients or query
        if not ing:
            return {"formatted": "Tell me what ingredients you have and I'll suggest recipes!"}

        system = (
            "You are a creative chef. The user has limited ingredients. Suggest 3 recipes they can make:\n"
            "For each recipe:\n"
            "1. Name of dish\n"
            "2. Which of their ingredients are used\n"
            "3. Any additional basic ingredients needed (salt, oil, etc.)\n"
            "4. Brief cooking instructions (5 steps max)\n"
            "5. Difficulty level (Easy/Medium/Hard)\n"
            "Be creative but practical."
        )
        user = f"I have these ingredients: {ing}\nWhat can I make?"

        response = self._ask_llm(system, user)
        return {"suggestions": response, "formatted": f"🥘 Recipes with your ingredients:\n\n{response}"}

    def meal_plan(self, query: str = "", days: str = "1", **kwargs) -> Dict[str, Any]:
        """Create a meal plan."""
        preferences = query or "balanced, healthy meals"

        system = (
            "You are a nutritionist and chef. Create a meal plan with:\n"
            "- Breakfast, Lunch, Snack, Dinner for each day\n"
            "- Include variety across meals\n"
            "- Keep meals practical and not too complex\n"
            "- Add brief descriptions (1 line each)\n"
            "- Consider nutritional balance"
        )
        user = f"Create a {days}-day meal plan. Preferences: {preferences}"

        response = self._ask_llm(system, user, max_tokens=1200)
        return {"meal_plan": response, "formatted": f"📅 Meal Plan:\n\n{response}"}

    def quick_recipe(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Suggest a quick recipe (under 30 minutes)."""
        preference = query or "anything quick and easy"

        system = (
            "You are a chef specializing in quick meals. Suggest a recipe that:\n"
            "- Takes 30 minutes or less total\n"
            "- Uses common, easy-to-find ingredients\n"
            "- Is simple to prepare\n"
            "Include: ingredients, steps, and total time."
        )
        user = f"Quick recipe suggestion: {preference}"

        response = self._ask_llm(system, user)
        return {"recipe": response, "formatted": f"⚡ Quick Recipe (Under 30 min):\n\n{response}"}

    def healthy_recipe(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Suggest a healthy recipe."""
        preference = query or "healthy and nutritious"

        system = (
            "You are a health-conscious chef. Suggest a healthy recipe that:\n"
            "- Is nutritious and balanced\n"
            "- Low in processed ingredients\n"
            "- Include approximate calories per serving\n"
            "- Note key nutrients (protein, fiber, etc.)\n"
            "Include: ingredients, steps, nutritional highlights."
        )
        user = f"Healthy recipe: {preference}"

        response = self._ask_llm(system, user)
        return {"recipe": response, "formatted": f"🥗 Healthy Recipe:\n\n{response}"}

    def cuisine_recipe(self, query: str = "", cuisine: str = "", **kwargs) -> Dict[str, Any]:
        """Suggest recipes from a specific cuisine."""
        cuisine_type = cuisine or query or "Indian"

        system = (
            f"You are an expert in {cuisine_type} cuisine. Suggest an authentic recipe:\n"
            "- Use traditional ingredients and techniques\n"
            "- Note any hard-to-find ingredients and substitutes\n"
            "- Include cultural context (1-2 sentences about the dish)\n"
            "- Full recipe with ingredients and steps"
        )
        user = f"Suggest an authentic {cuisine_type} recipe"

        response = self._ask_llm(system, user)
        return {"recipe": response, "formatted": f"🌍 {cuisine_type} Recipe:\n\n{response}"}

    def cooking_tip(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Get cooking tips and techniques."""
        topic = query or "general cooking"

        system = (
            "You are a professional chef sharing kitchen wisdom. Give 3-5 practical cooking tips:\n"
            "- Be specific and actionable\n"
            "- Include the 'why' behind each tip\n"
            "- Focus on techniques that make a real difference"
        )
        user = f"Cooking tips about: {topic}"

        response = self._ask_llm(system, user, max_tokens=600)
        return {"tips": response, "formatted": f"👨‍🍳 Cooking Tips:\n\n{response}"}

    def substitute(self, query: str = "", ingredient: str = "", **kwargs) -> Dict[str, Any]:
        """Find ingredient substitutes."""
        item = ingredient or query
        if not item:
            return {"formatted": "Which ingredient do you need a substitute for?"}

        system = (
            "You are a cooking expert. Suggest 3-4 substitutes for the ingredient:\n"
            "For each substitute:\n"
            "- What to use and the ratio/amount\n"
            "- How it changes the dish (taste, texture)\n"
            "- Best use case for this substitute"
        )
        user = f"What can I use instead of {item}?"

        response = self._ask_llm(system, user, max_tokens=500)
        return {"substitutes": response, "formatted": f"🔄 Substitutes for {item}:\n\n{response}"}

    def nutrition_info(self, query: str = "", dish: str = "", **kwargs) -> Dict[str, Any]:
        """Get approximate nutrition info."""
        food = dish or query
        if not food:
            return {"formatted": "Which dish do you want nutrition info for?"}

        system = (
            "You are a nutritionist. Provide approximate nutrition info per serving:\n"
            "- Calories\n"
            "- Protein, Carbs, Fat (in grams)\n"
            "- Key vitamins/minerals\n"
            "- Health benefits (2-3 points)\n"
            "- Any dietary notes (gluten-free, vegan, etc.)\n"
            "Note: these are estimates. Actual values may vary."
        )
        user = f"Nutrition info for: {food}"

        response = self._ask_llm(system, user, max_tokens=500)
        return {"nutrition": response, "formatted": f"📊 Nutrition Info — {food}:\n\n{response}"}