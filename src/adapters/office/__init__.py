from __future__ import annotations

from typing import Any

from src.adapters.base import DocumentAdapter, IntermediateDoc


class OfficeAdapter(DocumentAdapter):
    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        file_format = kwargs.get("format", "docx")

        if file_format == "xlsx":
            return self._parse_xlsx(raw_content, **kwargs)
        return self._parse_docx(raw_content, **kwargs)

    def _parse_docx(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        try:
            from docx import Document

            if isinstance(raw_content, bytes):
                import io
                doc = Document(io.BytesIO(raw_content))
            else:
                doc = Document(raw_content)

            sections: dict[str, str] = {}
            current_heading = ""
            current_content: list[str] = []
            title = ""

            for para in doc.paragraphs:
                if para.style and para.style.name and para.style.name.startswith("Heading"):
                    if current_heading and current_content:
                        sections[current_heading] = "\n".join(current_content).strip()
                    current_heading = para.text.strip()
                    current_content = []
                    if not title:
                        title = current_heading
                else:
                    if para.text.strip():
                        current_content.append(para.text.strip())

            if current_heading and current_content:
                sections[current_heading] = "\n".join(current_content).strip()

            tables: list[list[list[str]]] = []
            for table in doc.tables:
                table_data: list[list[str]] = []
                for row in table.rows:
                    row_data = [cell.text.strip() for cell in row.cells]
                    table_data.append(row_data)
                tables.append(table_data)

            return IntermediateDoc(
                raw_content=str(raw_content),
                source_format="docx",
                title=title,
                sections=sections,
                tables=tables,
            )
        except ImportError:
            return IntermediateDoc(
                raw_content=str(raw_content),
                source_format="docx",
                title="",
                sections={},
            )

    def _parse_xlsx(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        try:
            from openpyxl import load_workbook

            import io

            if isinstance(raw_content, bytes):
                wb = load_workbook(io.BytesIO(raw_content))
            else:
                wb = load_workbook(raw_content)

            tables: list[list[list[str]]] = []
            sections: dict[str, str] = {}
            title = ""

            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                if not title:
                    title = sheet_name

                table_data: list[list[str]] = []
                for row in ws.iter_rows(values_only=True):
                    row_data = [str(cell) if cell is not None else "" for cell in row]
                    table_data.append(row_data)

                if table_data:
                    tables.append(table_data)
                    sections[sheet_name] = f"Sheet with {len(table_data)} rows"

            return IntermediateDoc(
                raw_content=str(raw_content),
                source_format="xlsx",
                title=title,
                sections=sections,
                tables=tables,
            )
        except ImportError:
            return IntermediateDoc(
                raw_content=str(raw_content),
                source_format="xlsx",
                title="",
                sections={},
            )

    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        from src.adapters.markdown import MarkdownAdapter

        md_adapter = MarkdownAdapter()
        return md_adapter.map_to_uds(intermediate)
