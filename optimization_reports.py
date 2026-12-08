"""Save each optimization's summary, diff, and script versions locally."""

from __future__ import annotations

from datetime import datetime, timezone
import difflib
import hashlib
import os
from pathlib import Path
import re
import shutil
import tempfile
from uuid import uuid4


def save_report(
    directory: Path,
    original_script: str,
    optimized_script: str,
    script_name: str,
    change_summary: str,
) -> dict[str, str]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.slax", script_name):
        raise ValueError("script_name must be a simple .slax filename")
    for field, source in (
        ("original_script", original_script), ("optimized_script", optimized_script),
    ):
        if not source.strip() or len(source.encode("utf-8")) > 1024 * 1024:
            raise ValueError(f"{field} must be nonempty and at most 1 MiB")
    if not change_summary.strip() or len(change_summary) > 16000:
        raise ValueError("change_summary must contain 1 to 16000 characters")
    diff = "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in difflib.unified_diff(
            original_script.splitlines(keepends=True),
            optimized_script.splitlines(keepends=True),
            fromfile=f"a/{script_name}", tofile=f"b/{script_name}",
        )
    )
    added = sum(line.startswith("+") for line in diff.splitlines()[2:])
    removed = sum(line.startswith("-") for line in diff.splitlines()[2:])
    directory = directory.expanduser().resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    report_id = uuid4().hex
    created = datetime.now(timezone.utc).isoformat()
    longest_fence = max(
        (len(match.group()) for match in re.finditer(r"`{3,}", diff)), default=2,
    )
    fence = "`" * (longest_fence + 1)
    report = (
        f"# SLAX optimization: {script_name}\n\n"
        f"Created: {created}\n\n"
        f"## Summary\n\n{change_summary}\n\n"
        f"Changed lines: +{added} / -{removed}\n\n"
        "## Validation\n\n"
        "Review only. This tool has not checked syntax, functional equivalence, "
        "or memory savings. Saving this report does not access or modify a router.\n\n"
        f"Original SHA-256: `{hashlib.sha256(original_script.encode()).hexdigest()}`\n\n"
        f"Optimized SHA-256: `{hashlib.sha256(optimized_script.encode()).hexdigest()}`\n\n"
        "## Files\n\n"
        "- [Original script](./original.slax)\n"
        "- [Optimized candidate](./optimized.slax)\n"
        "- [Unified diff](./changes.diff)\n\n"
        "## Diff\n\n"
        + (f"{fence}diff\n{diff}{fence}\n" if diff else "No changes; the scripts are identical.\n")
    )
    pending = Path(tempfile.mkdtemp(prefix=".pending-", dir=directory))
    destination = directory / report_id
    try:
        contents = {
            "original.slax": original_script,
            "optimized.slax": optimized_script,
            "changes.diff": diff,
            "report.md": report,
        }
        for name, content in contents.items():
            with (pending / name).open("x", encoding="utf-8", newline="") as file:
                os.chmod(file.name, 0o600)
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
        pending.rename(destination)
    except (OSError, UnicodeError, TypeError, ValueError):
        shutil.rmtree(pending)
        raise
    return {
        "id": report_id,
        "directory": str(destination),
        "original_path": str(destination / "original.slax"),
        "optimized_path": str(destination / "optimized.slax"),
        "diff_path": str(destination / "changes.diff"),
        "report_path": str(destination / "report.md"),
    }
