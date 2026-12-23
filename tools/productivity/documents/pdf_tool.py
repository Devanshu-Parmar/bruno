"""
BRUNO — PDF Creation Tool
Generates PDF documents. Can auto-generate content via LLM.
"""

import re
from pathlib import Path
from typing import Dict, Any
from datetime import datetime

from config import settings
from tools.base_tool import BaseTool


class PDFTool(BaseTool):
    name = "pdf"
    description = "Create PDF documents from text, or generate content from a topic."
    category = "productivity"
    actions = {
        "create": "Create a PDF document",
        "create_pdf": "Create a PDF document (alias)",
    }

    def __init__(self):
        super().__init__()
        self._llm = None

    async def initialize(self):
        try:
            from core.llm.model_manager import ModelManager
            self._llm = ModelManager()
        except Exception:
            pass
        self._initialized = True

    def create(self, **kwargs) -> Dict[str, Any]:
        return self.create_pdf(**kwargs)

    def create_pdf(
        self,
        title: str = "",
        content: str = "",
        topic: str = "",
        filename: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a PDF. If no content given, generate it from topic/query via LLM."""
        topic = topic or query or ""

        # If no content, generate it
        if not content and topic:
            content = self._generate_content(topic)
            if not title:
                title = self._generate_title(topic)

        if not content:
            return {"formatted": "What should the PDF be about? Give me a topic or content."}

        title = title or "Document"
        title = self._clean_text(title)

        try:
            from fpdf import FPDF

            pdf = FPDF()
            pdf.set_auto_page_break(auto=True, margin=15)
            pdf.add_page()

            # ═══ CALCULATE SAFE WIDTH ═══
            # This prevents "not enough horizontal space" errors
            effective_width = pdf.w - pdf.l_margin - pdf.r_margin

            # ═══ TITLE ═══
            pdf.set_font("Helvetica", "B", 18)
            pdf.multi_cell(effective_width, 10, title, align="C")
            pdf.ln(3)

            # ═══ DATE ═══
            pdf.set_font("Helvetica", "I", 9)
            date_str = f"Generated on {datetime.now().strftime('%B %d, %Y')}"
            pdf.multi_cell(effective_width, 5, date_str, align="C")
            pdf.ln(6)

            # ═══ SEPARATOR LINE ═══
            pdf.set_draw_color(180, 180, 180)
            y = pdf.get_y()
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(6)

            # ═══ CONTENT ═══
            for line in content.split("\n"):
                line = line.strip()
                line = self._clean_text(line)

                if not line:
                    pdf.ln(3)
                    continue

                try:
                    if line.startswith("# "):
                        pdf.ln(4)
                        pdf.set_font("Helvetica", "B", 15)
                        pdf.multi_cell(effective_width, 8, line[2:].strip())
                        pdf.ln(2)

                    elif line.startswith("## "):
                        pdf.ln(3)
                        pdf.set_font("Helvetica", "B", 13)
                        pdf.multi_cell(effective_width, 7, line[3:].strip())
                        pdf.ln(1)

                    elif line.startswith("### "):
                        pdf.ln(2)
                        pdf.set_font("Helvetica", "B", 11)
                        pdf.multi_cell(effective_width, 6, line[4:].strip())
                        pdf.ln(1)

                    elif line.startswith("- ") or line.startswith("* "):
                        pdf.set_font("Helvetica", "", 10)
                        bullet_text = "  \u2022  " + line[2:]
                        # Use safe bullet if unicode fails
                        try:
                            bullet_text.encode('latin-1')
                        except UnicodeEncodeError:
                            bullet_text = "  -  " + line[2:]
                        pdf.multi_cell(effective_width, 5, bullet_text)

                    elif len(line) > 2 and line[0].isdigit() and ". " in line[:5]:
                        # Numbered list
                        pdf.set_font("Helvetica", "", 10)
                        pdf.multi_cell(effective_width, 5, "  " + line)

                    else:
                        pdf.set_font("Helvetica", "", 10)
                        pdf.multi_cell(effective_width, 5, line)

                except Exception:
                    # ═══ FALLBACK: force ASCII and try again ═══
                    try:
                        pdf.set_font("Helvetica", "", 10)
                        safe_line = line.encode('ascii', 'ignore').decode('ascii').strip()
                        if safe_line:
                            pdf.multi_cell(effective_width, 5, safe_line)
                    except Exception:
                        pass  # skip completely broken lines

            # ═══ SAVE ═══
            output_dir = Path(settings.BRUNO_DATA_DIR) / "documents"
            output_dir.mkdir(parents=True, exist_ok=True)

            safe_title = re.sub(r'[^\w\s-]', '', title).strip().replace(' ', '_')
            filename = filename or f"{safe_title}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
            if not filename.endswith(".pdf"):
                filename += ".pdf"
            filepath = output_dir / filename
            pdf.output(str(filepath))

            return {
                "success": True,
                "path": str(filepath),
                "title": title,
                "formatted": f"PDF created successfully!\n  Title: {title}\n  Saved to: {filepath}",
            }

        except ImportError:
            return {"error": "fpdf2 not installed. Run: pip install fpdf2"}
        except Exception as e:
            return {"error": f"PDF creation error: {e}"}

    # ════════════════════════════════════════════════════════
    # TEXT CLEANING
    # ════════════════════════════════════════════════════════

    def _clean_text(self, text: str) -> str:
        """Remove markdown formatting + characters that fpdf2 can't render."""
        if not text:
            return text

        # ─── STRIP MARKDOWN FORMATTING ───
        text = re.sub(r'\*\*\*(.+?)\*\*\*', r'\1', text)   # ***bold italic***
        text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)        # **bold**
        text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'\1', text)  # *italic* (not **)
        text = re.sub(r'__(.+?)__', r'\1', text)             # __bold__
        text = re.sub(r'(?<!_)_(?!_)(.+?)(?<!_)_(?!_)', r'\1', text)       # _italic_
        text = re.sub(r'`(.+?)`', r'\1', text)               # `code`
        text = re.sub(r'~~(.+?)~~', r'\1', text)             # ~~strikethrough~~

        # ─── UNICODE → ASCII REPLACEMENTS ───
        replacements = {
            "\u2018": "'",  "\u2019": "'",      # smart quotes
            "\u201c": '"',  "\u201d": '"',
            "\u2013": "-",  "\u2014": "--",      # dashes
            "\u2022": "-",  "\u2023": ">",       # bullets
            "\u2026": "...",                      # ellipsis
            "\u00a0": " ",  "\u200b": "",         # spaces
            "\u00b7": "-",  "\u25cf": "-",        # dots
            "\u25cb": "-",  "\u2192": "->",       # arrows
            "\u2190": "<-", "\u2264": "<=",
            "\u2265": ">=", "\u00d7": "x",
            "\u00f7": "/",  "\u2212": "-",
            "\u00b0": " deg", "\u00ae": "(R)",
            "\u2122": "(TM)", "\u00a9": "(C)",
            "\u2603": "",   "\u2764": "",         # emoji-like
        }
        for old, new in replacements.items():
            text = text.replace(old, new)

        # ─── REMOVE NON-LATIN-1 CHARACTERS ───
        cleaned = ""
        for char in text:
            try:
                char.encode('latin-1')
                cleaned += char
            except UnicodeEncodeError:
                pass  # skip

        # ─── BREAK VERY LONG WORDS (prevents rendering overflow) ───
        words = cleaned.split()
        safe_words = []
        for word in words:
            if len(word) > 60:
                chunks = [word[i:i+55] for i in range(0, len(word), 55)]
                safe_words.append(" ".join(chunks))
            else:
                safe_words.append(word)
        cleaned = " ".join(safe_words)

        return cleaned.strip()

    # ════════════════════════════════════════════════════════
    # LLM CONTENT GENERATION
    # ════════════════════════════════════════════════════════

    def _generate_content(self, topic: str) -> str:
        if not self._llm or not self._llm.is_available:
            return ""
        messages = [
            {"role": "system", "content": (
                "You are a professional document writer. Generate well-structured content for a PDF document.\n"
                "FORMATTING RULES (STRICT):\n"
                "- Use # for main headings, ## for subheadings, ### for sub-subheadings\n"
                "- Use - for bullet points\n"
                "- Use numbered lists like: 1. Item\n"
                "- Write 400-600 words\n"
                "FORBIDDEN:\n"
                "- Do NOT use **bold** or *italic* markers\n"
                "- Do NOT use emojis or special Unicode symbols\n"
                "- Do NOT use backtick code blocks\n"
                "- Use only plain ASCII text with # headers and - bullets"
            )},
            {"role": "user", "content": f"Write content for a document about: {topic}"},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=1500)
        return result.get("content", "")

    def _generate_title(self, topic: str) -> str:
        clean = topic.strip().rstrip(".")
        prefixes = [
            "create a pdf about ", "make a pdf about ", "pdf about ",
            "create a pdf on ", "make a pdf on ", "pdf on ",
            "create a document about ", "document about ",
            "write about ", "generate a pdf about ",
            "create a pdf for ", "make a pdf for ",
        ]
        for prefix in prefixes:
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
        return clean.title()[:60]