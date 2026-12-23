"""
BRUNO — Entertainment Tool
Movie, book, TV show, anime, and game recommendations using LLM.
"""

from typing import Dict, Any

from tools.base_tool import BaseTool


class EntertainmentTool(BaseTool):
    name = "entertainment"
    description = "Recommend movies, books, TV shows, anime, games, and podcasts based on your preferences."
    category = "intelligence"
    requires_internet = False
    actions = {
        "recommend": "Get a general entertainment recommendation",
        "recommend_movie": "Get movie recommendations",
        "recommend_book": "Get book recommendations",
        "recommend_show": "Get TV show recommendations",
        "recommend_anime": "Get anime recommendations",
        "recommend_game": "Get video game recommendations",
        "recommend_podcast": "Get podcast recommendations",
        "recommend_by_mood": "Get recommendations based on your current mood",
        "recommend_similar": "Get recommendations similar to something you liked",
        "whats_trending": "What's popular/trending right now",
        "review": "Get a quick review/summary of a movie, book, or show",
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
            self.logger.warning(f"Entertainment tool LLM init failed: {e}")
        self._initialized = True

    def _check_llm(self) -> bool:
        return self._llm is not None and self._llm.is_available

    def _ask_llm(self, system: str, user: str, temperature: float = 0.8, max_tokens: int = 700) -> str:
        if not self._check_llm():
            return "❌ LLM not available. Make sure Ollama is running."
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        result = self._llm.chat(messages=messages, temperature=temperature, max_tokens=max_tokens)
        return result.get("content", "No response from LLM.")

    def recommend(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Smart recommendation — auto-detects what type the user wants."""
        q = query.lower()

        if any(w in q for w in ["movie", "film", "watch", "cinema"]):
            return self.recommend_movie(query=query)
        elif any(w in q for w in ["book", "read", "novel", "author"]):
            return self.recommend_book(query=query)
        elif any(w in q for w in ["show", "series", "tv", "binge"]):
            return self.recommend_show(query=query)
        elif any(w in q for w in ["anime", "manga"]):
            return self.recommend_anime(query=query)
        elif any(w in q for w in ["game", "play", "gaming", "video game"]):
            return self.recommend_game(query=query)
        elif any(w in q for w in ["podcast", "listen"]):
            return self.recommend_podcast(query=query)
        elif any(w in q for w in ["similar", "like", "same as", "enjoyed"]):
            return self.recommend_similar(query=query)
        elif any(w in q for w in ["mood", "feeling", "happy", "sad", "bored", "stressed"]):
            return self.recommend_by_mood(query=query)

        # Default: give a mix
        system = (
            "You are an entertainment expert with great taste. Recommend:\n"
            "- 1 Movie 🎬\n"
            "- 1 TV Show 📺\n"
            "- 1 Book 📚\n"
            "For each: title, year/author, genre, a compelling 1-line pitch on why it's worth it.\n"
            "Pick things that are genuinely great, not just popular."
        )
        user = query or "Recommend something amazing to watch or read."

        response = self._ask_llm(system, user)
        return {"recommendations": response, "formatted": f"🎯 Top Picks For You:\n\n{response}"}

    def recommend_movie(self, query: str = "", genre: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend movies."""
        system = (
            "You are a film critic with encyclopedic knowledge. Recommend 3-5 movies:\n"
            "For each movie:\n"
            "- 🎬 **Title** (Year) — Genre\n"
            "- Director\n"
            "- ⭐ Rating (your rating out of 10)\n"
            "- 💬 Why watch it (2-3 sentences, no spoilers)\n"
            "Mix classics and recent films. Be opinionated — only recommend truly good films."
        )
        pref = f"Genre: {genre}. " if genre else ""
        user = f"{pref}Movie recommendations: {query}" if query else f"{pref}Recommend great movies to watch."

        response = self._ask_llm(system, user)
        return {"movies": response, "formatted": f"🎬 Movie Recommendations:\n\n{response}"}

    def recommend_book(self, query: str = "", genre: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend books."""
        system = (
            "You are a well-read literary advisor. Recommend 3-5 books:\n"
            "For each book:\n"
            "- 📚 **Title** by Author (Year)\n"
            "- Genre / Category\n"
            "- ⭐ Rating out of 10\n"
            "- 💬 Why read it (2-3 sentences, no spoilers)\n"
            "Include a mix of fiction and non-fiction if appropriate."
        )
        pref = f"Genre: {genre}. " if genre else ""
        user = f"{pref}Book recommendations: {query}" if query else f"{pref}Recommend great books to read."

        response = self._ask_llm(system, user)
        return {"books": response, "formatted": f"📚 Book Recommendations:\n\n{response}"}

    def recommend_show(self, query: str = "", genre: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend TV shows."""
        system = (
            "You are a TV critic. Recommend 3-5 TV shows:\n"
            "For each show:\n"
            "- 📺 **Title** (Year, Seasons) — Genre\n"
            "- Platform (Netflix, HBO, etc.)\n"
            "- ⭐ Rating out of 10\n"
            "- 💬 Why watch (2-3 sentences, no spoilers)\n"
            "Include completed and ongoing shows."
        )
        pref = f"Genre: {genre}. " if genre else ""
        user = f"{pref}TV show recommendations: {query}" if query else f"{pref}Recommend great shows to binge."

        response = self._ask_llm(system, user)
        return {"shows": response, "formatted": f"📺 TV Show Recommendations:\n\n{response}"}

    def recommend_anime(self, query: str = "", genre: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend anime."""
        system = (
            "You are an anime expert (otaku). Recommend 3-5 anime:\n"
            "For each:\n"
            "- 🎌 **Title** (Japanese + English name) — Episodes/Seasons\n"
            "- Genre\n"
            "- ⭐ Rating out of 10\n"
            "- 💬 Why watch (2-3 sentences, no spoilers)\n"
            "- Sub or Dub recommendation\n"
            "Include a mix of action, slice-of-life, and other genres."
        )
        pref = f"Genre: {genre}. " if genre else ""
        user = f"{pref}Anime recommendations: {query}" if query else f"{pref}Recommend great anime."

        response = self._ask_llm(system, user)
        return {"anime": response, "formatted": f"🎌 Anime Recommendations:\n\n{response}"}

    def recommend_game(self, query: str = "", platform: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend video games."""
        system = (
            "You are a gaming expert. Recommend 3-5 games:\n"
            "For each:\n"
            "- 🎮 **Title** (Year) — Platform(s)\n"
            "- Genre\n"
            "- ⭐ Rating out of 10\n"
            "- 💬 Why play (2-3 sentences)\n"
            "- ⏱️ Approximate play time\n"
            "Mix indie gems with AAA titles."
        )
        pref = f"Platform: {platform}. " if platform else ""
        user = f"{pref}Game recommendations: {query}" if query else f"{pref}Recommend great games."

        response = self._ask_llm(system, user)
        return {"games": response, "formatted": f"🎮 Game Recommendations:\n\n{response}"}

    def recommend_podcast(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend podcasts."""
        system = (
            "You are a podcast enthusiast. Recommend 3-5 podcasts:\n"
            "For each:\n"
            "- 🎙️ **Title** — Host(s)\n"
            "- Category\n"
            "- ⭐ Rating out of 10\n"
            "- 💬 Why listen (2-3 sentences)\n"
            "- 🎧 Best episode to start with"
        )
        user = f"Podcast recommendations: {query}" if query else "Recommend great podcasts."

        response = self._ask_llm(system, user)
        return {"podcasts": response, "formatted": f"🎙️ Podcast Recommendations:\n\n{response}"}

    def recommend_by_mood(self, query: str = "", mood: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend based on mood."""
        current_mood = mood or query or "bored"

        system = (
            "You are an entertainment therapist. Based on the user's mood, recommend:\n"
            "- 1 Movie 🎬\n"
            "- 1 TV Show 📺\n"
            "- 1 Book 📚\n"
            "- 1 Song/Album 🎵\n"
            "Explain WHY each pick matches their mood. Be empathetic and thoughtful."
        )
        user = f"I'm feeling {current_mood}. What should I watch/read/listen to?"

        response = self._ask_llm(system, user)
        return {"recommendations": response, "formatted": f"💭 For your mood ({current_mood}):\n\n{response}"}

    def recommend_similar(self, query: str = "", title: str = "", **kwargs) -> Dict[str, Any]:
        """Recommend similar content."""
        reference = title or query
        if not reference:
            return {"formatted": "Tell me something you enjoyed and I'll find similar content!"}

        system = (
            "You are an entertainment expert. The user enjoyed something specific. "
            "Recommend 5 similar things:\n"
            "- Analyze WHY they might have liked it (themes, style, mood)\n"
            "- Recommend 5 similar titles with brief reasons\n"
            "- Include at least one underrated/hidden gem\n"
            "Can be same or different medium (movie → book is fine)."
        )
        user = f"I loved '{reference}'. What else would I enjoy?"

        response = self._ask_llm(system, user)
        return {"similar": response, "formatted": f"🎯 If you liked '{reference}':\n\n{response}"}

    def whats_trending(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """What's popular right now (LLM's knowledge cutoff)."""
        system = (
            "You are an entertainment journalist. Share what's trending/popular:\n"
            "- 🎬 Movies currently popular\n"
            "- 📺 TV shows everyone's watching\n"
            "- 📚 Bestselling books\n"
            "- 🎮 Hot games\n"
            "Note: your knowledge has a cutoff date, so mention that these are recent as of your training data."
        )
        user = query or "What's trending in entertainment right now?"

        response = self._ask_llm(system, user)
        return {"trending": response, "formatted": f"📈 Trending Now:\n\n{response}"}

    def review(self, query: str = "", title: str = "", **kwargs) -> Dict[str, Any]:
        """Quick review of a specific title."""
        item = title or query
        if not item:
            return {"formatted": "What do you want a review of? (movie, book, show, etc.)"}

        system = (
            "You are a critic. Give a concise review:\n"
            "- 📝 **Summary** (2-3 sentences, no major spoilers)\n"
            "- ✅ **Pros** (3 points)\n"
            "- ❌ **Cons** (2 points)\n"
            "- ⭐ **Rating**: X/10\n"
            "- 🎯 **Who would enjoy it**: describe the ideal viewer/reader\n"
            "- 💬 **Verdict**: 1 sentence final take"
        )
        user = f"Review: {item}"

        response = self._ask_llm(system, user)
        return {"review": response, "formatted": f"📝 Review — {item}:\n\n{response}"}