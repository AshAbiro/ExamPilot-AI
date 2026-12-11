"""HTML educational content extraction using Python's built-in HTMLParser (Phase 1.4)."""

from __future__ import annotations

from html.parser import HTMLParser

from data_pipeline.extractors.base import (
    ExtractedDocumentData,
    ExtractionError,
    RawExtractedBlock,
    SegmentType,
)

_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "template"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_BLOCK_TAGS = frozenset({"p", "li", "blockquote", "pre", "article", "section", "div"})


class _StructuredHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip_depth = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.current_heading: str | None = None
        self.active_heading_tag: str | None = None
        self.heading_buf: list[str] = []
        self.in_table = False
        self.in_row = False
        self.in_cell = False
        self.cell_buf: list[str] = []
        self.row_cells: list[str] = []
        self.table_rows: list[list[str]] = []
        self.text_buf: list[str] = []
        self.blocks: list[RawExtractedBlock] = []

    def _flush_text(self) -> None:
        content = " ".join("".join(self.text_buf).split()).strip()
        self.text_buf.clear()
        if content:
            self.blocks.append(
                RawExtractedBlock(
                    segment_type=SegmentType.PARAGRAPH,
                    content=content,
                    heading=self.current_heading,
                )
            )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if tag == "title":
            self.in_title = True
        elif tag in _HEADING_TAGS:
            self._flush_text()
            self.active_heading_tag = tag
            self.heading_buf.clear()
        elif tag == "table":
            self._flush_text()
            self.in_table = True
            self.table_rows.clear()
        elif tag == "tr" and self.in_table:
            self.in_row = True
            self.row_cells.clear()
        elif tag in ("td", "th") and self.in_row:
            self.in_cell = True
            self.cell_buf.clear()
        elif tag in _BLOCK_TAGS and not self.in_table:
            self._flush_text()
        elif tag == "br":
            self.text_buf.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        if tag == "title":
            self.in_title = False
        elif tag == self.active_heading_tag:
            heading_text = " ".join("".join(self.heading_buf).split()).strip()
            self.heading_buf.clear()
            self.active_heading_tag = None
            if heading_text:
                self.current_heading = heading_text
                self.blocks.append(
                    RawExtractedBlock(
                        segment_type=SegmentType.HEADING,
                        content=heading_text,
                        heading=heading_text,
                    )
                )
        elif tag in ("td", "th") and self.in_cell:
            cell = " ".join("".join(self.cell_buf).split()).strip()
            self.row_cells.append(cell)
            self.cell_buf.clear()
            self.in_cell = False
        elif tag == "tr" and self.in_row:
            if any(c for c in self.row_cells):
                self.table_rows.append(list(self.row_cells))
            self.row_cells.clear()
            self.in_row = False
        elif tag == "table" and self.in_table:
            if self.table_rows:
                rendered = "\n".join(" | ".join(row) for row in self.table_rows)
                self.blocks.append(
                    RawExtractedBlock(
                        segment_type=SegmentType.TABLE,
                        content=rendered,
                        heading=self.current_heading,
                        metadata={"rows": self.table_rows},
                    )
                )
            self.table_rows.clear()
            self.in_table = False
        elif tag in _BLOCK_TAGS and not self.in_table:
            self._flush_text()

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_title:
            self.title_parts.append(data)
        elif self.active_heading_tag is not None:
            self.heading_buf.append(data)
        elif self.in_cell:
            self.cell_buf.append(data)
        elif not self.in_table:
            self.text_buf.append(data)

    def close(self) -> None:
        super().close()
        self._flush_text()


def extract_html(data: bytes) -> ExtractedDocumentData:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
    if not text.strip():
        raise ExtractionError("empty_html", "HTML document is empty")
    parser = _StructuredHtmlParser()
    parser.feed(text)
    parser.close()
    title = " ".join("".join(parser.title_parts).split()).strip() or None
    return ExtractedDocumentData(
        extractor_name="html_parser",
        blocks=tuple(parser.blocks),
        title=title,
        structured_metadata={"title": title} if title else {},
    )
