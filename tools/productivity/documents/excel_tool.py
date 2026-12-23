"""
BRUNO — Excel Spreadsheet Tool
Creates .xlsx spreadsheets with LLM-generated tabular data.
"""

import re
from pathlib import Path
from typing import Dict, Any, List, Tuple
from datetime import datetime

from config import settings
from tools.base_tool import BaseTool


class ExcelTool(BaseTool):
    name = "excel"
    description = "Create Excel (.xlsx) spreadsheets from data or generate from a topic."
    category = "productivity"
    actions = {
        "create": "Create an Excel spreadsheet",
        "create_spreadsheet": "Create an Excel spreadsheet (alias)",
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
        return self.create_spreadsheet(**kwargs)

    def create_spreadsheet(
        self,
        title: str = "",
        content: str = "",
        topic: str = "",
        filename: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Create a spreadsheet. If no content, generate tabular data via LLM."""
        topic = topic or query or ""

        if not content and topic:
            content = self._generate_content(topic)
            if not title:
                title = self._generate_title(topic)

        if not content:
            return {"formatted": "What should the spreadsheet contain? Give me a topic or data."}

        title = title or "Spreadsheet"

        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

            wb = Workbook()
            ws = wb.active
            # Excel sheet names max 31 chars, no special chars
            safe_sheet = re.sub(r'[\\/*?\[\]:]', '', title)[:31]
            ws.title = safe_sheet or "Sheet1"

            # Parse content into headers + rows
            headers, rows = self._parse_table_content(content)

            # ═══ STYLES ═══
            header_font = Font(bold=True, color="FFFFFF", size=11, name="Calibri")
            header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
            header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell_align = Alignment(vertical="top", wrap_text=True)
            thin_border = Border(
                left=Side(style="thin"),
                right=Side(style="thin"),
                top=Side(style="thin"),
                bottom=Side(style="thin"),
            )
            alt_fill = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")

            # ═══ WRITE HEADERS ═══
            for col_idx, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_idx, value=header)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_align
                cell.border = thin_border

            # ═══ WRITE DATA ROWS ═══
            for row_idx, row_data in enumerate(rows, 2):
                for col_idx, value in enumerate(row_data, 1):
                    cell = ws.cell(
                        row=row_idx,
                        column=col_idx,
                        value=self._parse_value(value),
                    )
                    cell.border = thin_border
                    cell.alignment = cell_align
                    # Alternate row shading
                    if row_idx % 2 == 0:
                        cell.fill = alt_fill

            # ═══ AUTO-FIT COLUMN WIDTHS ═══
            for col_cells in ws.columns:
                max_length = 0
                col_letter = col_cells[0].column_letter
                for cell in col_cells:
                    if cell.value:
                        max_length = max(max_length, len(str(cell.value)))
                ws.column_dimensions[col_letter].width = min(max_length + 4, 45)

            # ═══ FREEZE HEADER ROW ═══
            ws.freeze_panes = "A2"

            # ═══ SAVE ═══
            output_dir = Path(settings.BRUNO_DATA_DIR) / "documents"
            output_dir.mkdir(parents=True, exist_ok=True)
            safe_fn = re.sub(r'[^\w\s-]', '', title).strip().replace(' ', '_')
            filename = filename or f"{safe_fn}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
            if not filename.endswith(".xlsx"):
                filename += ".xlsx"
            filepath = output_dir / filename
            wb.save(str(filepath))

            return {
                "success": True,
                "path": str(filepath),
                "title": title,
                "formatted": (
                    f"Excel spreadsheet created!\n"
                    f"  Title: {title}\n"
                    f"  Columns: {len(headers)}  |  Rows: {len(rows)}\n"
                    f"  Saved to: {filepath}"
                ),
            }

        except ImportError:
            return {"error": "openpyxl not installed. Run: pip install openpyxl"}
        except Exception as e:
            return {"error": f"Excel creation error: {e}"}

    # ════════════════════════════════════════════════════════
    # CONTENT PARSING
    # ════════════════════════════════════════════════════════

    def _parse_table_content(self, content: str) -> Tuple[List[str], List[List[str]]]:
        """
        Parse LLM output into headers and rows.
        Handles multiple formats:
          HEADERS: A | B | C  +  ROW: 1 | 2 | 3
          | A | B | C |  (markdown table)
          A, B, C  (CSV-like)
        """
        lines = [l.strip() for l in content.strip().split("\n") if l.strip()]

        headers: List[str] = []
        rows: List[List[str]] = []

        for line in lines:
            # Skip markdown headers and separator lines
            if line.startswith("#"):
                continue
            stripped = line.replace("|", "").replace("-", "").replace(":", "").replace("+", "").replace(" ", "")
            if not stripped:
                continue

            # ── Format 1: HEADERS: / ROW: ──
            if line.upper().startswith("HEADERS:") or line.upper().startswith("HEADER:"):
                headers = [h.strip() for h in line.split(":", 1)[1].split("|") if h.strip()]
            elif line.upper().startswith("ROW:"):
                row = [v.strip() for v in line.split(":", 1)[1].split("|") if v.strip() or True]
                # Keep empty values but strip whitespace
                row = [v.strip() for v in line.split(":", 1)[1].split("|")]
                row = [v.strip() for v in row if v.strip() != ""]
                if not row:
                    row = [v.strip() for v in line.split(":", 1)[1].split("|")]
                rows.append(row)

            # ── Format 2: Pipe-delimited (markdown table) ──
            elif "|" in line:
                parts = [p.strip() for p in line.split("|")]
                parts = [p for p in parts if p]  # remove empty from leading/trailing |
                if parts:
                    if not headers:
                        headers = parts
                    else:
                        rows.append(parts)

            # ── Format 3: Comma-separated ──
            elif "," in line and line.count(",") >= 1:
                parts = [p.strip() for p in line.split(",")]
                if not headers:
                    headers = parts
                else:
                    rows.append(parts)

        # ── FALLBACKS ──
        if not headers and rows:
            headers = [f"Column {i+1}" for i in range(len(rows[0]))]

        if not headers:
            # Last resort: one column with all content
            headers = ["Content"]
            rows = [[l] for l in lines if not l.startswith("#") and l.strip()]

        # Normalize row lengths to match header count
        num_cols = len(headers)
        for i, row in enumerate(rows):
            while len(row) < num_cols:
                row.append("")
            rows[i] = row[:num_cols]

        return headers, rows

    def _parse_value(self, value: str) -> Any:
        """Convert string to number if possible."""
        if not isinstance(value, str):
            return value
        v = value.strip()
        if not v:
            return ""
        # Remove currency/percentage symbols for numeric parsing
        v_clean = v.replace("$", "").replace(",", "").replace("%", "").strip()
        try:
            if "." in v_clean:
                return float(v_clean)
            return int(v_clean)
        except ValueError:
            return value.strip()

    # ════════════════════════════════════════════════════════
    # LLM CONTENT GENERATION
    # ════════════════════════════════════════════════════════

    def _generate_content(self, topic: str) -> str:
        if not self._llm or not self._llm.is_available:
            return ""
        messages = [
            {"role": "system", "content": (
                "Generate tabular data for a spreadsheet.\n"
                "Format your response EXACTLY like this:\n\n"
                "HEADERS: Column1 | Column2 | Column3 | Column4\n"
                "ROW: Value1 | Value2 | Value3 | Value4\n"
                "ROW: Value5 | Value6 | Value7 | Value8\n\n"
                "RULES:\n"
                "- Generate 8-15 rows of realistic, varied data\n"
                "- Use 3-6 columns appropriate for the topic\n"
                "- Include numeric data where relevant\n"
                "- Use plain text only, no markdown, no emojis\n"
                "- Every line must start with either HEADERS: or ROW:\n"
                "- Separate values with | (pipe character)"
            )},
            {"role": "user", "content": f"Create spreadsheet data about: {topic}"},
        ]
        result = self._llm.chat(messages=messages, temperature=0.6, max_tokens=1500)
        return result.get("content", "")

    def _generate_title(self, topic: str) -> str:
        clean = topic.strip().rstrip(".")
        prefixes = [
            "create an excel about ", "create a spreadsheet about ",
            "make an excel about ", "make a spreadsheet about ",
            "excel about ", "spreadsheet about ",
            "create an excel on ", "create a spreadsheet on ",
            "excel on ", "spreadsheet on ",
            "create an excel for ", "create a spreadsheet for ",
        ]
        for prefix in prefixes:
            if clean.lower().startswith(prefix):
                clean = clean[len(prefix):]
        return clean.title()[:60]