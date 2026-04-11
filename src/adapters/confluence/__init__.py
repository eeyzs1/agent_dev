from __future__ import annotations

from typing import Any

from src.adapters.base import DocumentAdapter, IntermediateDoc


class ConfluenceAdapter(DocumentAdapter):
    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("utf-8")

        from html.parser import HTMLParser

        class ConfluenceHTMLParser(HTMLParser):
            def __init__(self) -> None:
                super().__init__()
                self.title = ""
                self.sections: dict[str, str] = {}
                self.current_heading = ""
                self.current_content: list[str] = []
                self.in_heading = False
                self.in_body = False

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    self.in_heading = True
                    if self.current_heading and self.current_content:
                        joined = "\n".join(self.current_content)
                        self.sections[self.current_heading] = joined.strip()
                    self.current_content = []
                if tag == "body":
                    self.in_body = True

            def handle_endtag(self, tag: str) -> None:
                if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    self.in_heading = False
                if tag == "p" and self.in_body:
                    self.current_content.append("")

            def handle_data(self, data: str) -> None:
                text = data.strip()
                if not text:
                    return
                if self.in_heading:
                    self.current_heading = text
                    if not self.title:
                        self.title = text
                else:
                    self.current_content.append(text)

        parser = ConfluenceHTMLParser()
        parser.feed(raw_content)

        if parser.current_heading and parser.current_content:
            parser.sections[parser.current_heading] = "\n".join(parser.current_content).strip()

        return IntermediateDoc(
            raw_content=raw_content,
            source_format="confluence",
            title=parser.title,
            sections=parser.sections,
        )

    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        from src.adapters.markdown import MarkdownAdapter

        md_adapter = MarkdownAdapter()
        return md_adapter.map_to_uds(intermediate)
