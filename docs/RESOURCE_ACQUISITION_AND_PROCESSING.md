# Resource acquisition and processing (Phases 1.3–1.4)

Discovery (Phase 1.2) records **metadata only**. Acquisition downloads a
resource's file, and processing turns that file into text segments. Both run
only after a human has approved the resource **and** granted the specific
permission for that operation. Unknown rights never count as permission.

## Rights gates

| Operation | Requires |
|---|---|
| Remote download (`acquire run`, acquisition jobs) | resource `approved`; rights not expired; `download` **and** `storage` permission `allowed`/`conditional`; source approved, not suspended, `acquisition_allowed`; URL on the source's approved domains |
| Manual upload (`POST /admin/resources/{id}/upload`) | resource not restricted/rejected/archived; rights not expired; `storage` permission granted |
| Processing (`process run`, `POST /admin/resources/{id}/process`) | resource `approved`; rights not expired; `internal_processing` permission granted; a verified, non-quarantined artifact |

A refused remote download is audited (`resource_acquisitions`, status
`blocked`, code `rights_blocked`), and the resource is marked `blocked`. The
refusal is committed before the error is returned, so it is never lost.

## Download safety (`data_pipeline/acquisition/downloader.py`)

- Redirects are **not** followed automatically. Each hop is checked again
  (scheme, approved domain, public address) and capped by
  `EXAMPILOT_ACQUISITION_MAX_REDIRECTS`.
- DNS answers are pinned to the addresses that were checked, so the request
  can't be steered to a private network (SSRF).
- robots.txt is respected. Requests are paced per host. `Retry-After` is
  honoured up to a limit; longer waits fail instead of hanging.
- Size cap `EXAMPILOT_ACQUISITION_MAX_BYTES` (default 25 MiB), enforced on the
  wire *and* after decompression (gzip/deflate bombs).
- The content is sniffed and must match the declared `Content-Type`.
  Executables are never accepted. ZIP/DOCX containers are checked for path
  traversal, entry count, total size and compression ratio.
- Conditional requests (`ETag` / `Last-Modified`) make repeat downloads
  cheap; `304 Not Modified` is recorded as such.

## Storage (`data_pipeline/acquisition/storage.py`)

- Files are stored under `EXAMPILOT_STORAGE_ROOT` (default `data/`) as
  `acquired/<sha256 prefix>/<sha256>.<ext>`. Invalid payloads go to
  `quarantine/`.
- Every path is resolved and must stay inside its folder. Reads verify the
  SHA-256 checksum (`acquire verify`).
- `data/acquired/` and `data/quarantine/` are git-ignored: acquired content
  is never committed.
- Identical content already stored for another resource is not stored twice.
  The attempt is audited as `duplicate` and the resource is flagged as a
  possible duplicate. Nothing is merged automatically.

## Processing (`data_pipeline/extractors/`)

| Format | Extractor |
|---|---|
| Plain text, Markdown | `text_extractor` |
| HTML | `html_extractor` (scripts/styles dropped) |
| PDF | `pdf_extractor` (pypdf when installed, otherwise a built-in stream decoder; scanned pages flagged `needs_ocr`) |
| DOCX | `docx_extractor` (defusedxml) |
| CSV, JSON | `tabular_extractor` (question/answer fields kept as separate segments) |
| MP3, WAV | `audio_extractor` (metadata only) |

Text is Unicode-normalised (NFC, Bangla and English) and split into segments
(heading, paragraph, question, answer, table). Each segment keeps its page
number and heading where known, plus a checksum. Every processed document
records the processor version, the artifact checksum and its provenance
(source URL, source, publisher).

Processing is **incremental**: the same artifact with the same processor
version is not processed again unless forced.

**Not implemented:**
- OCR and audio transcription are interfaces (`OcrHook`, `TranscriptionHook`)
  with no provider. A scanned PDF ends as `needs_ocr`; nothing is guessed.
- Missing text, answers or page numbers are never invented.

## Jobs and recovery

Acquisition and processing jobs live in PostgreSQL (`acquisition_jobs`,
`processing_jobs`), with at most one active job per resource.

- `acquire work` and the processing drain claim jobs with
  `FOR UPDATE SKIP LOCKED`.
- Failures are retried with exponential backoff up to `max_attempts`.
- Cancellation is checked between network reads.
- Jobs left `running` by a crashed worker are requeued, or failed once their
  attempts are used up (`app/services/job_recovery.py`). Unexpected errors
  are handled the same way, so a resource is never blocked by a stranded job.

## Operator commands

```text
python -m app.cli acquire run <resource-id> --actor <you> [--force]
python -m app.cli acquire verify <resource-id>
python -m app.cli acquire work --actor <you>
python -m app.cli process run <resource-id> --actor <you> [--force]
```

Admin API (local-only, token auth, `EXAMPILOT_ADMIN_API_ENABLED=true`):
- `POST /api/v1/admin/resources/{id}/upload`
- `POST /api/v1/admin/resources/{id}/process`
- `GET /api/v1/admin/resources/{id}/artifacts`
- `GET /api/v1/admin/resources/{id}/documents`
- `GET /api/v1/admin/acquisition-jobs`
- `POST /api/v1/admin/acquisition-jobs/{id}/cancel`
