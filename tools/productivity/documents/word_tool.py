"""
BRUNO — Word Document Tool
Creates .docx documents with LLM content generation.
"""

from pathlib import Path
from typing import Dict, Any
from datetime import datetime

from config import settings
from tools.base_tool import BaseTool


class WordTool(BaseTool):
    name = "word"
    description = "Create Word (.docx) documents from text or generate from a topic."
    category = "productivity"
    actions = {
        "create": "Create a Word document",
        "create_document": "Create a Word document (alias)",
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
        return self.create_document(**kwargs)

    def create_document(
        self,
        title: str = "",
        content: str = "",
        topic: str = "",
        filename: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        topic = topic or query or ""

        if not content and topic:
            content = self._generate_content(topic)
            if not title:
                title = self._generate_title(topic)

        if not content:
            return {"formatted": "What should the document be about? Give me a topic or content."}

        title = title or "Document"

        try:
            from docx import Document
            from docx.shared import Pt, Inches
            from docx.enum.text import WD_ALIGN_PARAGRAPH

            doc = Document()

            # Title
            heading = doc.add_heading(title, level=0)
            heading.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Date
            date_para = doc.add_paragraph()
            date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = date_para.add_run(f"Generated on {datetime.now().strftime('%B %d, %Y')}")
            run.font.size = Pt(10)
            run.italic = True

            doc.add_paragraph()  # spacer

            # Content
            for line in content.split("\n"):
                line = line.strip()
                if not line:
                    continue
                elif line.startswith("# "):
                    doc.add_heading(line[2:], level=1)
                elif line.startswith("## "):
                    doc.add_heading(line[3:], level=2)
                elif line.startswith("### "):
                    doc.add_heading(line[4:], level=3)
                elif line.startswith("- ") or line.startswith("* "):
                    doc.add_paragraph(line[2:], style="List Bullet")
                elif line[0].isdigit() and ". " in line[:4]:
                    doc.add_paragraph(line.split(". ", 1)[1], style="List Number")
                else:
                    doc.add_paragraph(line)

            # Save
            output_dir = Path(settings.BRUNO_DATA_DIR) / "documents"
            output_dir.mkdir(parents=True, exist_ok=True)
            filename = filename or f"{title.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
            if not filename.endswith(".docx"):
                filename += ".docx"
            filepath = output_dir / filename
            doc.save(str(filepath))

            return {
                "success": True,
                "path": str(filepath),
                "title": title,
                "formatted": f"📝 Word document created: {filepath}",
            }

        except ImportError:
            return {"error": "python-docx not installed. Run: pip install python-docx"}
        except Exception as e:
            return {"error": f"Word doc error: {e}"}

    def _generate_content(self, topic: str) -> str:
        if not self._llm or not self._llm.is_available:
            return ""
        messages = [
            {"role": "system", "content": (
                "You are a professional document writer. Generate well-structured content. "
                "Use markdown headers (# ## ###), bullet points (- ), and numbered lists. "
                "Write 300-500 words. Be professional and thorough."
            )},
            {"role": "user", "content": f"Write content for a document about: {topic}"},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=1200)
        return result.get("content", "")

    def _generate_title(self, topic: str) -> str:
        clean = topic.strip().rstrip(".")
        for prefix in ["create a document about ", "make a document about ",
                       "word document about ", "write about ", "document about ",
                       "create a word doc about ", "doc about "]:
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
        return clean.title()[:60]