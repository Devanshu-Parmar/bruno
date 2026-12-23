"""
BRUNO — News Tool
Fetches headlines from RSS feeds. No API key required.
Can fetch full article content from URLs.
"""

import re
import random
from typing import Optional, List, Dict, Any
from datetime import datetime

from tools.base_tool import BaseTool
from config import settings


class NewsTool(BaseTool):
    name = "news"
    description = "Get latest news headlines from RSS feeds."
    category = "intelligence"
    requires_internet = True
    actions = {
        "get_headlines": "Get latest news headlines",
        "search_news": "Search news by keyword",
        "get_article_detail": "Get full details of a specific news article",
    }

    def __init__(self):
        super().__init__()
        self._last_articles: List[Dict[str, Any]] = []

    def get_headlines(
        self,
        count: int = 5,
        **kwargs,
    ) -> Dict[str, Any]:
        """Fetch latest headlines from configured RSS feeds."""
        try:
            import feedparser
        except ImportError:
            return {"error": "feedparser not installed: pip install feedparser"}

        all_articles = []
        feeds = settings.news.rss_feeds

        for feed_url in feeds:
            try:
                feed = feedparser.parse(feed_url)
                source = feed.feed.get("title", feed_url)

                for entry in feed.entries[:count]:
                    # Try to get full content from RSS (some feeds include it)
                    content = ""
                    if hasattr(entry, "content") and entry.content:
                        content = entry.content[0].get("value", "")
                    elif hasattr(entry, "summary_detail"):
                        content = entry.summary_detail.get("value", "")
                    
                    summary = entry.get("summary", "")
                    
                    # Clean HTML from both
                    content = self._clean_html(content)
                    summary = self._clean_html(summary)
                    
                    # Use whichever is longer
                    best_summary = content if len(content) > len(summary) else summary

                    # Parse publish time
                    published_raw = entry.get("published", "")
                    time_ago = self._format_time_ago(published_raw)

                    all_articles.append({
                        "title": entry.get("title", "No title"),
                        "source": source,
                        "link": entry.get("link", ""),
                        "published": published_raw,
                        "time_ago": time_ago,
                        "summary": best_summary[:2000],
                    })
            except Exception as e:
                self.logger.warning(f"Feed error ({feed_url}): {e}")

        all_articles = all_articles[:count]
        self._last_articles = all_articles

        # ── Natural formatted output ──
        intros = [
            "Here's what's happening right now:",
            "Here's the latest news:",
            "Here's what's making headlines:",
            "Today's top stories:",
            "What's going on in the world:",
        ]

        summary_parts = [random.choice(intros), ""]
        for i, article in enumerate(all_articles, 1):
            summary_parts.append(f"  {i}. {article['title']}")
            time_str = article.get('time_ago', '')
            if time_str:
                summary_parts.append(f"     {article['source']} · {time_str}")
            else:
                summary_parts.append(f"     {article['source']}")
            summary_parts.append("")  # blank line between articles

        return {
            "articles": all_articles,
            "count": len(all_articles),
            "formatted": "\n".join(summary_parts),
        }

    def search_news(self, query: str = "", **kwargs) -> Dict[str, Any]:
        """Search headlines by keyword in previously fetched OR fresh articles."""
        if self._last_articles and query:
            articles_to_search = self._last_articles
        else:
            result = self.get_headlines(count=20)
            if "error" in result:
                return result
            articles_to_search = result["articles"]

        if not query:
            return {
                "articles": articles_to_search[:5],
                "formatted": "Here are the latest headlines.",
            }

        query_lower = query.lower()
        # Split query into words for flexible matching
        query_words = [w for w in query_lower.split() if len(w) > 2]
        
        scored = []
        for article in articles_to_search:
            title_lower = article.get("title", "").lower()
            summary_lower = article.get("summary", "").lower()
            score = 0
            for word in query_words:
                if word in title_lower:
                    score += 3  # title match worth more
                if word in summary_lower:
                    score += 1
            if score > 0:
                scored.append((score, article))
        
        scored.sort(key=lambda x: x[0], reverse=True)
        matched = [a for _, a in scored[:5]]

        if not matched:
            return {
                "articles": [],
                "count": 0,
                "formatted": f"No news found about '{query}'.",
            }

        summary_parts = [f"News about '{query}' ({len(matched)} found):", ""]
        for i, article in enumerate(matched, 1):
            summary_parts.append(f"  {i}. {article['title']} — {article['source']}")
            if article.get("summary"):
                snippet = article["summary"][:300].strip()
                summary_parts.append(f"     {snippet}")
            summary_parts.append("")

        return {
            "articles": matched,
            "count": len(matched),
            "formatted": "\n".join(summary_parts),
        }

    def get_article_detail(
        self,
        index: int = 0,
        keyword: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Get full details of a specific article, fetching content from URL if needed."""
        articles = self._last_articles
        if not articles:
            result = self.get_headlines(count=10)
            if "error" in result:
                return result
            articles = result["articles"]

        # Match by keyword
        if keyword:
            keyword_lower = keyword.lower()
            keyword_words = [w for w in keyword_lower.split() if len(w) > 2]
            
            best_match = None
            best_score = 0
            for article in articles:
                title_lower = article.get("title", "").lower()
                summary_lower = article.get("summary", "").lower()
                score = 0
                for w in keyword_words:
                    if w in title_lower:
                        score += 3
                    if w in summary_lower:
                        score += 1
                if score > best_score:
                    best_score = score
                    best_match = article
            
            if best_match:
                return self._get_full_article(best_match)

        # Match by index
        if 0 <= index < len(articles):
            return self._get_full_article(articles[index])

        return {
            "error": f"Article not found. {len(articles)} articles available.",
            "articles": articles,
        }

    def _get_full_article(self, article: Dict[str, Any]) -> Dict[str, Any]:
        """
        Get full article content. 
        First uses RSS summary, then tries to fetch actual page.
        """
        summary = article.get("summary", "")
        link = article.get("link", "")
        
        # If RSS summary is short, try fetching the actual page
        full_content = summary
        if len(summary) < 500 and link:
            fetched = self._fetch_article_from_url(link)
            if fetched and len(fetched) > len(summary):
                full_content = fetched

        detail_parts = [
            f"📰 {article.get('title', 'No title')}",
            f"Source: {article.get('source', 'Unknown')}",
        ]
        
        time_ago = article.get('time_ago', article.get('published', ''))
        if time_ago:
            detail_parts.append(f"Published: {time_ago}")

        if full_content:
            detail_parts.append(f"\n{full_content}")
        else:
            detail_parts.append("\nNo detailed content available from the feed.")

        if link:
            detail_parts.append(f"\n🔗 Read full story: {link}")

        return {
            "article": article,
            "full_content": full_content,
            "formatted": "\n".join(detail_parts),
            "title": article.get("title", ""),
            "summary": full_content,
            "link": link,
        }

    def _fetch_article_from_url(self, url: str) -> str:
        """
        Best-effort: fetch article content from URL.
        Uses requests + BeautifulSoup to extract article text.
        """
        try:
            import requests
            from bs4 import BeautifulSoup
        except ImportError:
            self.logger.debug("requests/bs4 not available for article fetching")
            return ""

        try:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                )
            }
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # Remove script, style, nav, footer elements
            for tag in soup(["script", "style", "nav", "footer", "header", 
                           "aside", "iframe", "form"]):
                tag.decompose()

            # Try common article containers first
            article_selectors = [
                "article",
                '[role="main"]',
                ".article-body",
                ".story-body",
                ".post-content",
                ".entry-content",
                ".article__body",
                "#article-body",
                ".content__article-body",  # BBC
                '[data-component="text-block"]',  # BBC
            ]

            content_parts = []
            
            for selector in article_selectors:
                container = soup.select_one(selector)
                if container:
                    paragraphs = container.find_all("p")
                    for p in paragraphs:
                        text = p.get_text(strip=True)
                        if len(text) > 30:  # Skip tiny fragments
                            content_parts.append(text)
                    if content_parts:
                        break

            # Fallback: just get all <p> tags
            if not content_parts:
                paragraphs = soup.find_all("p")
                for p in paragraphs:
                    text = p.get_text(strip=True)
                    if len(text) > 50:
                        content_parts.append(text)

            if content_parts:
                full_text = "\n\n".join(content_parts[:15])  # Limit paragraphs
                # Limit total length
                if len(full_text) > 3000:
                    full_text = full_text[:3000] + "..."
                return full_text

        except Exception as e:
            self.logger.debug(f"Article fetch failed ({url}): {e}")

        return ""

    def _clean_html(self, text: str) -> str:
        """Remove HTML tags from text."""
        if not text:
            return ""
        clean = re.sub(r'<[^>]+>', '', text)
        clean = re.sub(r'\s+', ' ', clean).strip()
        # Decode common HTML entities
        clean = clean.replace("&amp;", "&")
        clean = clean.replace("&lt;", "<")
        clean = clean.replace("&gt;", ">")
        clean = clean.replace("&quot;", '"')
        clean = clean.replace("&#39;", "'")
        clean = clean.replace("&nbsp;", " ")
        return clean

    def _format_time_ago(self, published_str: str) -> str:
        """Convert RSS date string to 'X hours ago' format."""
        if not published_str:
            return ""
        
        try:
            from email.utils import parsedate_to_datetime
            pub_dt = parsedate_to_datetime(published_str)
            now = datetime.now(pub_dt.tzinfo) if pub_dt.tzinfo else datetime.now()
            diff = now - pub_dt
            
            seconds = int(diff.total_seconds())
            if seconds < 60:
                return "just now"
            elif seconds < 3600:
                mins = seconds // 60
                return f"{mins} minute{'s' if mins != 1 else ''} ago"
            elif seconds < 86400:
                hours = seconds // 3600
                return f"{hours} hour{'s' if hours != 1 else ''} ago"
            elif seconds < 604800:
                days = seconds // 86400
                return f"{days} day{'s' if days != 1 else ''} ago"
            else:
                return pub_dt.strftime("%B %d, %Y")
        except Exception:
            return published_str