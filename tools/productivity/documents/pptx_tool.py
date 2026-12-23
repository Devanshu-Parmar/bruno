"""
BRUNO — PowerPoint Presentation Tool
Creates .pptx presentations with LLM-generated slide content.
"""

import re
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime

from config import settings
from tools.base_tool import BaseTool


class PPTXTool(BaseTool):
    name = "pptx"
    description = "Create PowerPoint (.pptx) presentations from a topic."
    category = "productivity"
    actions = {
        "create": "Create a PowerPoint presentation",
        "create_presentation": "Create a PowerPoint presentation (alias)",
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
        return self.create_presentation(**kwargs)

    def create_presentation(
        self,
        title: str = "",
        content: str = "",
        topic: str = "",
        filename: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a presentation. If no content, generate slides via LLM."""
        topic = topic or query or ""

        if not content and topic:
            content = self._generate_content(topic)
            if not title:
                title = self._generate_title(topic)

        if not content:
            return {"formatted": "What should the presentation be about? Give me a topic."}

        title = title or "Presentation"

        try:
            from pptx import Presentation
            from pptx.util import Inches, Pt, Emu
            from pptx.dml.color import RGBColor
            from pptx.enum.text import PP_ALIGN

            prs = Presentation()
            # Standard widescreen 16:9
            prs.slide_width = Inches(13.333)
            prs.slide_height = Inches(7.5)

            # Parse content into slides
            slides_data = self._parse_slides(content, title)

            for i, slide_data in enumerate(slides_data):
                slide_title = slide_data.get("title", f"Slide {i+1}")
                bullets = slide_data.get("bullets", [])
                subtitle = slide_data.get("subtitle", "")

                if i == 0:
                    # ═══ TITLE SLIDE ═══
                    try:
                        layout = prs.slide_layouts[0]  # Title Slide
                    except IndexError:
                        layout = prs.slide_layouts[0]

                    slide = prs.slides.add_slide(layout)

                    if slide.shapes.title:
                        slide.shapes.title.text = slide_title
                        for para in slide.shapes.title.text_frame.paragraphs:
                            para.font.size = Pt(36)
                            para.font.bold = True

                    # Subtitle placeholder
                    if len(slide.placeholders) > 1:
                        sub = subtitle or f"Generated on {datetime.now().strftime('%B %d, %Y')}"
                        slide.placeholders[1].text = sub
                        for para in slide.placeholders[1].text_frame.paragraphs:
                            para.font.size = Pt(18)

                else:
                    # ═══ CONTENT SLIDE ═══
                    try:
                        layout = prs.slide_layouts[1]  # Title and Content
                    except IndexError:
                        layout = prs.slide_layouts[0]

                    slide = prs.slides.add_slide(layout)

                    if slide.shapes.title:
                        slide.shapes.title.text = slide_title

                    # Add bullet points to body placeholder
                    if len(slide.placeholders) > 1 and bullets:
                        body = slide.placeholders[1]
                        tf = body.text_frame
                        tf.clear()

                        for j, bullet in enumerate(bullets):
                            bullet = self._clean_slide_text(bullet)
                            if not bullet:
                                continue

                            if j == 0:
                                tf.text = bullet
                                tf.paragraphs[0].font.size = Pt(18)
                            else:
                                p = tf.add_paragraph()
                                p.text = bullet
                                p.font.size = Pt(18)
                                p.level = 0

                    elif bullets:
                        # Fallback: add a text box if no placeholder
                        from pptx.util import Inches
                        left = Inches(1)
                        top = Inches(2)
                        width = Inches(11)
                        height = Inches(4.5)
                        txBox = slide.shapes.add_textbox(left, top, width, height)
                        tf = txBox.text_frame
                        tf.word_wrap = True
                        for j, bullet in enumerate(bullets):
                            bullet = self._clean_slide_text(bullet)
                            if not bullet:
                                continue
                            if j == 0:
                                tf.text = bullet
                            else:
                                p = tf.add_paragraph()
                                p.text = bullet

            # ═══ SAVE ═══
            output_dir = Path(settings.BRUNO_DATA_DIR) / "documents"
            output_dir.mkdir(parents=True, exist_ok=True)
            safe_fn = re.sub(r'[^\w\s-]', '', title).strip().replace(' ', '_')
            filename = filename or f"{safe_fn}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pptx"
            if not filename.endswith(".pptx"):
                filename += ".pptx"
            filepath = output_dir / filename
            prs.save(str(filepath))

            return {
                "success": True,
                "path": str(filepath),
                "title": title,
                "formatted": (
                    f"Presentation created!\n"
                    f"  Title: {title}\n"
                    f"  Slides: {len(slides_data)}\n"
                    f"  Saved to: {filepath}"
                ),
            }

        except ImportError:
            return {"error": "python-pptx not installed. Run: pip install python-pptx"}
        except Exception as e:
            return {"error": f"Presentation error: {e}"}

    # ════════════════════════════════════════════════════════
    # SLIDE PARSING
    # ════════════════════════════════════════════════════════

    def _parse_slides(self, content: str, title: str) -> List[Dict[str, Any]]:
        """Parse LLM content into slide data structures."""
        slides = []
        current_slide = None

        for line in content.split("\n"):
            line = line.strip()
            if not line:
                continue

            # Clean markdown
            line = re.sub(r'\*\*(.+?)\*\*', r'\1', line)
            line = re.sub(r'\*(.+?)\*', r'\1', line)
            line = re.sub(r'`(.+?)`', r'\1', line)

            # ── Detect slide boundaries ──
            is_slide_marker = False

            if line.upper().startswith("SLIDE:"):
                slide_title = line.split(":", 1)[1].strip()
                is_slide_marker = True
            elif line.startswith("# ") and not line.startswith("## "):
                slide_title = line[2:].strip()
                is_slide_marker = True
            elif line.startswith("## "):
                slide_title = line[3:].strip()
                is_slide_marker = True

            if is_slide_marker:
                if current_slide:
                    slides.append(current_slide)
                current_slide = {"title": slide_title, "bullets": []}

            elif line.startswith("- ") or line.startswith("* "):
                if current_slide is None:
                    current_slide = {"title": title, "bullets": []}
                current_slide["bullets"].append(line[2:].strip())

            elif len(line) > 2 and line[0].isdigit() and ". " in line[:5]:
                if current_slide is None:
                    current_slide = {"title": title, "bullets": []}
                # Extract text after "1. "
                num_text = line.split(". ", 1)[1] if ". " in line else line
                current_slide["bullets"].append(num_text.strip())

            elif current_slide is not None and line:
                # Regular text → treat as bullet
                current_slide["bullets"].append(line)

        if current_slide:
            slides.append(current_slide)

        # ── ENSURE TITLE SLIDE ──
        if not slides:
            lines = [l.strip() for l in content.split("\n") if l.strip()]
            slides = [
                {"title": title, "subtitle": f"Generated on {datetime.now().strftime('%B %d, %Y')}"},
                {"title": "Overview", "bullets": lines[:6]},
            ]
        elif slides[0].get("bullets"):
            # First slide has bullets → add a proper title slide before it
            slides.insert(0, {
                "title": title,
                "subtitle": f"Generated on {datetime.now().strftime('%B %d, %Y')}",
            })

        # ── LIMIT BULLETS PER SLIDE (max 6 for readability) ──
        final_slides = []
        for slide in slides:
            bullets = slide.get("bullets", [])
            if len(bullets) > 6:
                # Split into multiple slides
                for chunk_idx in range(0, len(bullets), 6):
                    chunk = bullets[chunk_idx:chunk_idx + 6]
                    suffix = f" (cont.)" if chunk_idx > 0 else ""
                    final_slides.append({
                        "title": slide["title"] + suffix,
                        "bullets": chunk,
                    })
            else:
                final_slides.append(slide)

        return final_slides

    def _clean_slide_text(self, text: str) -> str:
        """Clean text for slide content."""
        if not text:
            return text
        text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
        text = re.sub(r'\*(.+?)\*', r'\1', text)
        text = re.sub(r'`(.+?)`', r'\1', text)
        return text.strip()

    # ════════════════════════════════════════════════════════
    # LLM CONTENT GENERATION
    # ════════════════════════════════════════════════════════

    def _generate_content(self, topic: str) -> str:
        if not self._llm or not self._llm.is_available:
            return ""
        messages = [
            {"role": "system", "content": (
                "Generate content for a PowerPoint presentation.\n"
                "Format EXACTLY like this:\n\n"
                "SLIDE: Title of First Slide\n"
                "- Key point one\n"
                "- Key point two\n"
                "- Key point three\n\n"
                "SLIDE: Title of Second Slide\n"
                "- Key point one\n"
                "- Key point two\n"
                "- Key point three\n\n"
                "RULES:\n"
                "- Create 4-6 slides\n"
                "- Each slide has 3-5 bullet points\n"
                "- Keep bullets concise (under 15 words each)\n"
                "- Every slide MUST start with SLIDE: followed by the title\n"
                "- Every bullet MUST start with - \n"
                "- Use plain text only. No bold, italic, emojis, or special characters"
            )},
            {"role": "user", "content": f"Create a presentation about: {topic}"},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=1500)
        return result.get("content", "")

    def _generate_title(self, topic: str) -> str:
        clean = topic.strip().rstrip(".")
        prefixes = [
            "create a presentation about ", "create a powerpoint about ",
            "make a presentation about ", "make a powerpoint about ",
            "presentation about ", "powerpoint about ",
            "create slides about ", "make slides about ",
            "slides about ", "pptx about ",
            "create a pptx about ",
        ]
        for prefix in prefixes:
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
        return clean.title()[:60]