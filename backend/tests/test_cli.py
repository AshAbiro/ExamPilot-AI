"""Operational CLI: argument safety, registry validation, export scoping and CSV safety."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli
from app.models.enums import LicenseStatus, PermissionStatus, ReviewStatus
from app.models.resource import ResourceRecord
from tests.conftest import make_settings
from tests.discovery_support import session_factory_for


@pytest.mark.parametrize(
    "argv",
    [
        ["sources", "enable", "ielts-official"],
        ["discover", "ielts-official"],
        ["jobs", "enqueue", "ielts-official"],
        ["rights", "expire"],
        ["admin-token", "create", "x", "--role", "admin"],
        ["resources", "import-file", "ielts-official", "rows.csv"],
    ],
)
def test_mutating_commands_require_an_actor(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(argv)
    assert exc.value.code == 2


def test_invalid_enum_values_are_rejected() -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(
            ["rights", "set", "--source", "s", "--permission", "everything", "--status", "allowed",
             "--reason", "r", "--actor", "a"]
        )  # fmt: skip


def test_sources_validate_needs_no_database(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["sources", "validate"]) == 0
    assert "registry OK: 120 sources" in capsys.readouterr().out


def test_scheduler_refuses_when_disabled(capsys: pytest.CaptureFixture[str]) -> None:
    args = cli.build_parser().parse_args(["scheduler", "run-once"])
    with pytest.raises(Exception, match="disabled"):
        cli._scheduler(args, None, make_settings())  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    capsys.readouterr()


def _export(
    session: Session, tmp_path: Path, scope: str, fmt: str = "csv"
) -> tuple[Path, argparse.Namespace]:
    out = tmp_path / f"export.{fmt}"
    args = cli.build_parser().parse_args(
        ["resources", "export", "--scope", scope, "--format", fmt, "--output", str(out)]
    )
    assert cli._resources_export(args, session_factory_for(session), make_settings()) == 0  # pyright: ignore[reportPrivateUsage]
    return out, args


def test_public_export_contains_only_public_resources_and_is_formula_safe(
    seeded_session: Session, tmp_path: Path
) -> None:
    record = seeded_session.scalars(select(ResourceRecord).order_by(ResourceRecord.title)).first()
    assert record is not None
    record.title = '=HYPERLINK("https://evil.example","click")'
    record.license_status = LicenseStatus.VERIFIED
    record.permission_evidence = "confidential evidence text"
    record.review_notes = "internal reviewer note"
    record.verification_status = ReviewStatus.APPROVED
    record.public_display_status = PermissionStatus.ALLOWED
    seeded_session.flush()

    out, _ = _export(seeded_session, tmp_path, "public")
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM for spreadsheet programs
    text = raw.decode("utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    assert len(rows) == 1
    assert rows[0]["title"].startswith("'=HYPERLINK")
    assert "confidential" not in text
    assert "internal reviewer" not in text


def test_public_export_is_empty_when_nothing_is_approved(
    seeded_session: Session, tmp_path: Path
) -> None:
    out, _ = _export(seeded_session, tmp_path, "public", "json")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["items"] == []


def test_inventory_export_lists_all_records_metadata_only(
    seeded_session: Session, tmp_path: Path
) -> None:
    out, _ = _export(seeded_session, tmp_path, "inventory", "json")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert len(body["items"]) == 4
    assert all(i["verification_status"] == "discovered" for i in body["items"])
    assert "review_notes" not in body["fields"]
    assert "permission_evidence" not in body["fields"]


def test_export_refuses_to_overwrite(seeded_session: Session, tmp_path: Path) -> None:
    (tmp_path / "export.csv").write_text("keep me", encoding="utf-8")
    with pytest.raises(cli.CliError, match="exists"):
        _export(seeded_session, tmp_path, "public")
    assert (tmp_path / "export.csv").read_text(encoding="utf-8") == "keep me"
