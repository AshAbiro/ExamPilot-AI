"""Phase 1.3 & 1.4 tests: acquisition safety, storage, quarantine, and content extraction."""

from __future__ import annotations

import io
import json
import struct
import wave
import zipfile
import zlib
from pathlib import Path

import httpx
import pytest

from data_pipeline.acquisition.downloader import (
    AcquisitionRequest,
    SafeAcquisitionFetcher,
)
from data_pipeline.acquisition.policy import AcquisitionPolicy, RetryPolicy
from data_pipeline.acquisition.storage import ArtifactStorage, StorageSecurityError
from data_pipeline.cleaners.text_normalizer import (
    analyze_text,
    normalize_bangla_digits,
    normalize_text,
)
from data_pipeline.extractors.base import ExtractionError, SegmentType
from data_pipeline.extractors.pipeline import preprocess_bytes
from data_pipeline.validators.file_types import (
    FileKind,
    inspect_zip_container,
    validate_acquired_bytes,
)

PUBLIC_RESOLVER = lambda _host: ["93.184.216.34"]  # noqa: E731


def _make_wav_bytes(duration_frames: int = 800, rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * duration_frames)
    return buf.getvalue()


def _make_docx_bytes(
    paragraphs: list[tuple[str, str | None]], table_rows: list[list[str]] | None = None
) -> bytes:
    body_parts: list[str] = []
    for text, style in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        body_parts.append(f"<w:p>{ppr}<w:r><w:t>{text}</w:t></w:r></w:p>")
    if table_rows:
        rows_xml = "".join(
            "<w:tr>"
            + "".join(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in row)
            + "</w:tr>"
            for row in table_rows
        )
        body_parts.append(f"<w:tbl>{rows_xml}</w:tbl>")

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body_parts)}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _make_pdf_bytes(
    pages_text: list[str], *, compress: bool = False, with_image: bool = False
) -> bytes:
    objects: list[bytes] = []
    page_ids: list[int] = []
    next_id = 3  # 1=Catalog, 2=Pages
    body_objs: dict[int, bytes] = {}

    for text in pages_text:
        content_id = next_id
        page_id = next_id + 1
        next_id += 2
        page_ids.append(page_id)
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_data = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode(
            "latin-1", errors="replace"
        )
        if compress:
            comp = zlib.compress(stream_data)
            body_objs[content_id] = (
                f"<< /Length {len(comp)} /Filter /FlateDecode >>\nstream\n".encode()
                + comp
                + b"\nendstream"
            )
        else:
            body_objs[content_id] = (
                f"<< /Length {len(stream_data)} >>\nstream\n".encode()
                + stream_data
                + b"\nendstream"
            )
        img_note = b" /XObject << /Im1 99 0 R >>" if with_image else b""
        body_objs[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /Contents {content_id} 0 R".encode() + img_note + b" >>"
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    all_objs: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode(),
        **body_objs,
    }
    if with_image:
        all_objs[99] = b"<< /Type /XObject /Subtype /Image /Width 10 /Height 10 >>"

    out = bytearray(b"%PDF-1.4\n")
    for oid in sorted(all_objs):
        objects.append(f"{oid} 0 obj\n".encode() + all_objs[oid] + b"\nendobj\n")
    out.extend(b"".join(objects))
    out.extend(b"%%EOF\n")
    return bytes(out)


# ------------------------------------------------------------------ file validation & zip safety
def test_validate_acquired_bytes_covers_permitted_formats() -> None:
    allowed = AcquisitionPolicy().allowed_file_kinds
    assert validate_acquired_bytes(_make_pdf_bytes(["Hello"]), "application/pdf", allowed).accepted
    assert (
        validate_acquired_bytes(_make_docx_bytes([("Title", "Heading1")]), None, allowed).sniffed
        is FileKind.DOCX
    )
    assert validate_acquired_bytes(_make_wav_bytes(), "audio/wav", allowed).sniffed is FileKind.WAV
    assert (
        validate_acquired_bytes(b"RIFF\x10\x00\x00\x00WEBPdata", "image/webp", allowed).sniffed
        is FileKind.WEBP
    )
    assert (
        validate_acquired_bytes(b"# Heading\n\nBody", "text/markdown", allowed).sniffed
        is FileKind.MARKDOWN
    )
    assert validate_acquired_bytes(b"col1,col2\n1,2\n", "text/csv", allowed).sniffed is FileKind.CSV


def test_zip_container_blocks_path_traversal_and_zip_bomb() -> None:
    bad_path = io.BytesIO()
    with zipfile.ZipFile(bad_path, "w") as zf:
        zf.writestr("../../etc/passwd", "x")
    ok, _kind, reason = inspect_zip_container(bad_path.getvalue())
    assert not ok
    assert "unsafe path" in (reason or "")

    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"A" * 2_000_000)
    ok2, _kind2, reason2 = inspect_zip_container(bomb.getvalue(), max_uncompressed_bytes=500_000)
    assert not ok2
    assert "exceeds" in (reason2 or "")


def test_truncated_pdf_and_corrupt_wav_rejected() -> None:
    allowed = AcquisitionPolicy().allowed_file_kinds
    assert not validate_acquired_bytes(b"%PDF-1.4\ntruncated", "application/pdf", allowed).accepted
    assert not validate_acquired_bytes(
        b"RIFF\x00\x00\x00\x00WAVEbad", "audio/wav", allowed
    ).accepted


# ------------------------------------------------------------------ storage & quarantine
def test_artifact_storage_store_verify_and_quarantine(tmp_path: Path) -> None:
    storage = ArtifactStorage(tmp_path)
    payload = b"# Notes\nContent"
    stored1 = storage.store_verified(payload, file_kind=FileKind.MARKDOWN)
    stored2 = storage.store_verified(payload, file_kind=FileKind.MARKDOWN)
    assert not stored1.reused_existing
    assert stored2.reused_existing
    assert storage.verify_integrity(stored1.relative_path, stored1.sha256)
    assert storage.read_verified(stored1.relative_path, stored1.sha256) == payload

    with pytest.raises(StorageSecurityError):
        storage.resolve_acquired("../../secret.txt")

    q = storage.quarantine(b"MZevil", reference_id="res-1", reason="executable")
    assert q.absolute_path.is_file()
    assert q.absolute_path.with_suffix(".meta.json").is_file()


# ------------------------------------------------------------------ safe downloader
def test_downloader_enforces_ssrf_redirects_conditional_and_quarantine() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/doc.pdf":
            if request.headers.get("if-none-match") == '"v1"':
                return httpx.Response(304, headers={"etag": '"v1"'})
            return httpx.Response(
                200,
                stream=httpx.ByteStream(_make_pdf_bytes(["IELTS Reading Practice"])),
                headers={"content-type": "application/pdf", "etag": '"v1"'},
            )
        if request.url.path == "/redir-internal":
            return httpx.Response(302, headers={"location": "https://127.0.0.1/secret"})
        if request.url.path == "/evil-exe":
            return httpx.Response(
                200,
                stream=httpx.ByteStream(b"MZ\x90\x00binary"),
                headers={"content-type": "application/pdf"},
            )
        return httpx.Response(404)

    policy = AcquisitionPolicy(
        min_seconds_between_requests_per_host=1.0,
        retry=RetryPolicy(max_attempts=2, base_delay_seconds=0.0),
    )
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    fetcher = SafeAcquisitionFetcher(
        client=client, policy=policy, resolver=PUBLIC_RESOLVER, sleep=lambda _s: None
    )

    ok = fetcher.download(
        AcquisitionRequest(
            resource_id="r1",
            url="https://example.org/doc.pdf",
            approved_domains=("example.org",),
        )
    )
    assert ok.outcome == "succeeded"
    assert ok.file_kind is FileKind.PDF
    assert ok.etag == '"v1"'

    not_mod = fetcher.download(
        AcquisitionRequest(
            resource_id="r1",
            url="https://example.org/doc.pdf",
            approved_domains=("example.org",),
            etag='"v1"',
        )
    )
    assert not_mod.outcome == "not_modified"

    blocked = fetcher.download(
        AcquisitionRequest(
            resource_id="r2",
            url="https://example.org/redir-internal",
            approved_domains=("example.org",),
        )
    )
    assert blocked.outcome == "blocked"

    quarantined = fetcher.download(
        AcquisitionRequest(
            resource_id="r3",
            url="https://example.org/evil-exe",
            approved_domains=("example.org",),
        )
    )
    assert quarantined.outcome == "quarantined"


def test_downloader_respects_robots_and_cancellation() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, stream=httpx.ByteStream(b"hi"))
        )
    )
    fetcher = SafeAcquisitionFetcher(
        client=client,
        policy=AcquisitionPolicy(min_seconds_between_requests_per_host=1.0),
        resolver=PUBLIC_RESOLVER,
        robots_check=lambda _u: (False, "Disallowed"),
        sleep=lambda _s: None,
    )
    res = fetcher.download(
        AcquisitionRequest(
            resource_id="r1",
            url="https://example.org/private.txt",
            approved_domains=("example.org",),
        )
    )
    assert res.outcome == "blocked"
    assert res.error_code == "blocked_robots_txt"

    cancelled_fetcher = SafeAcquisitionFetcher(
        client=client,
        policy=AcquisitionPolicy(min_seconds_between_requests_per_host=1.0),
        resolver=PUBLIC_RESOLVER,
        is_cancelled=lambda: True,
        sleep=lambda _s: None,
    )
    cres = cancelled_fetcher.download(
        AcquisitionRequest(
            resource_id="r1",
            url="https://example.org/ok.txt",
            approved_domains=("example.org",),
        )
    )
    assert cres.outcome == "cancelled"


# ------------------------------------------------------------------ preprocessing & extractors
def test_bangla_normalization_and_mixed_language() -> None:
    raw = "\ufeffবাংলা   টেক্সট\u09af\u09bc  এবং English text ১২৩\r\n\r\n\r\n"
    cleaned = normalize_text(raw)
    assert "\u09df" in cleaned
    assert normalize_bangla_digits("১২৩") == "123"
    metrics = analyze_text(cleaned)
    assert metrics.bangla_chars > 0
    assert metrics.latin_chars > 0
    assert 0.1 < metrics.bangla_ratio < 0.9


def test_extract_pdf_compressed_multipage_and_scanned() -> None:
    pdf_bytes = _make_pdf_bytes(
        ["Passage 1: Reading test", "1. What is the main idea?\n\nAnswer: B"], compress=True
    )
    res = preprocess_bytes(
        pdf_bytes,
        file_kind=FileKind.PDF,
        resource_id="res-1",
        source_url="https://example.org/p.pdf",
        publisher="Open Org",
        license_identifier="CC-BY-4.0",
    )
    assert res.page_count == 2
    assert not res.needs_ocr
    assert any(s.page_number == 1 for s in res.segments)
    assert any(s.page_number == 2 for s in res.segments)
    assert res.provenance.content_origin == "extracted"

    scanned_pdf = _make_pdf_bytes([""], with_image=True)
    scanned_res = preprocess_bytes(
        scanned_pdf,
        file_kind=FileKind.PDF,
        resource_id="res-2",
        source_url="https://example.org/scan.pdf",
        publisher="Open Org",
    )
    assert scanned_res.is_scanned
    assert scanned_res.needs_ocr
    assert "needs_ocr" in scanned_res.quality.flags

    ocr_res = preprocess_bytes(
        scanned_pdf,
        file_kind=FileKind.PDF,
        resource_id="res-2",
        source_url="https://example.org/scan.pdf",
        publisher="Open Org",
        ocr_hook=lambda _b, page: f"OCR text on page {page}",
    )
    assert not ocr_res.needs_ocr
    assert "OCR text on page 1" in ocr_res.extracted_text


def test_extract_html_docx_json_csv_markdown_and_audio() -> None:
    html = (
        b"<html><head><title>Guide</title><script>alert(1)</script></head>"
        b"<body><h1>Section 1</h1><p>Q1. Choose one.</p>"
        b"<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table></body></html>"
    )
    hres = preprocess_bytes(
        html,
        file_kind=FileKind.HTML,
        resource_id="r-html",
        source_url="https://example.org/g.html",
        publisher="Org",
    )
    assert "alert(1)" not in hres.extracted_text
    assert any(s.segment_type is SegmentType.TABLE for s in hres.segments)
    assert any(s.segment_type is SegmentType.QUESTION for s in hres.segments)

    docx = _make_docx_bytes(
        [("Reading Module", "Heading1"), ("Passage text about ecology and climate science.", None)],
        table_rows=[["Band", "Score"], ["7.0", "30"]],
    )
    dres = preprocess_bytes(
        docx,
        file_kind=FileKind.DOCX,
        resource_id="r-docx",
        source_url="https://example.org/d.docx",
        publisher="Org",
    )
    assert dres.title == "Reading Module"
    assert any(s.segment_type is SegmentType.TABLE for s in dres.segments)

    json_payload = json.dumps([{"question": "2 + 2 = ?", "answer": "4"}]).encode("utf-8")
    jres = preprocess_bytes(
        json_payload,
        file_kind=FileKind.JSON,
        resource_id="r-json",
        source_url="https://example.org/q.json",
        publisher="Org",
    )
    assert any(s.segment_type is SegmentType.QUESTION for s in jres.segments)
    assert any(s.segment_type is SegmentType.ANSWER for s in jres.segments)

    wav_res = preprocess_bytes(
        _make_wav_bytes(),
        file_kind=FileKind.WAV,
        resource_id="r-wav",
        source_url="https://example.org/a.wav",
        publisher="Org",
    )
    assert wav_res.structured_metadata["sample_rate_hz"] == 8000
    assert wav_res.structured_metadata["transcribed"] is False

    # MP3 with ID3v2 + MPEG1 Layer III frame header (128kbps @ 44100Hz)
    mp3_bytes = (
        b"ID3\x03\x00\x00\x00\x00\x00\x00"
        + struct.pack(">BBBB", 0xFF, 0xFB, 0x90, 0x00)
        + b"\x00" * 512
    )
    mres = preprocess_bytes(
        mp3_bytes,
        file_kind=FileKind.MP3,
        resource_id="r-mp3",
        source_url="https://example.org/a.mp3",
        publisher="Org",
        transcription_hook=lambda _b, _fmt: "Speaker A: Welcome to the listening test.",
    )
    assert mres.structured_metadata["bitrate_kbps"] == 128
    assert mres.structured_metadata["transcribed"] is True
    assert any(s.segment_type is SegmentType.TRANSCRIPT_CUE for s in mres.segments)


def test_malformed_document_raises_extraction_error() -> None:
    with pytest.raises(ExtractionError):
        preprocess_bytes(
            b"not a pdf",
            file_kind=FileKind.PDF,
            resource_id="bad",
            source_url="https://example.org/bad.pdf",
            publisher="Org",
        )
