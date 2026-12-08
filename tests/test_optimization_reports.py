import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

import pytest

import server


ORIGINAL = 'version 1.0;\nmatch / { <output> "before"; }'
OPTIMIZED = 'version 1.0;\nmatch / { <output> "after"; }'
SUMMARY = "Replace the output value; example change for report testing."


@pytest.fixture()
def reports(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "GENERATED_DIR", tmp_path / "generated")
    return tmp_path / "generated" / "optimizations"


def save(**overrides):
    args = {
        "original_script": ORIGINAL,
        "optimized_script": OPTIMIZED,
        "change_summary": SUMMARY,
        "script_name": "example.slax",
    }
    return server.save_slax_optimization(**(args | overrides))


def test_saves_readable_summary_diff_and_exact_scripts(reports, tmp_path):
    result = save()
    report = Path(result["report_path"]).read_text()
    diff = Path(result["diff_path"]).read_text()
    assert SUMMARY in report
    assert diff in report
    assert "Changed lines: +1 / -1" in report
    assert "has not checked syntax, functional equivalence" in report
    assert Path(result["original_path"]).read_bytes() == ORIGINAL.encode()
    assert Path(result["optimized_path"]).read_bytes() == OPTIMIZED.encode()
    assert Path(result["directory"]).parent == reports
    assert Path(result["report_path"]).stat().st_mode & 0o777 == 0o600
    assert Path(result["directory"]).stat().st_mode & 0o777 == 0o700
    (tmp_path / "example.slax").write_text(ORIGINAL)
    subprocess.run(
        ["git", "apply", "--no-index", "-"], input=diff, text=True,
        cwd=tmp_path, check=True, capture_output=True,
    )
    assert (tmp_path / "example.slax").read_text() == OPTIMIZED


def test_unchanged_script_has_explicit_no_change_report(reports):
    result = save(optimized_script=ORIGINAL)
    assert Path(result["diff_path"]).read_text() == ""
    assert "No changes; the scripts are identical." in Path(result["report_path"]).read_text()


def test_parallel_saves_preserve_each_report(reports):
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: save(), range(3)))
    assert len({result["directory"] for result in results}) == 3
    for result in results:
        assert Path(result["report_path"]).is_file()
    assert len(list(reports.iterdir())) == 3


@pytest.mark.parametrize("overrides", [
    {"script_name": "../escape.slax"},
    {"original_script": ""},
    {"optimized_script": " "},
    {"optimized_script": "x" * (1024 * 1024 + 1)},
    {"change_summary": ""},
    {"change_summary": "x" * 16001},
])
def test_invalid_input_does_not_create_files(reports, overrides):
    with pytest.raises(ValueError):
        save(**overrides)
    assert not reports.exists()


def test_write_error_is_reported_without_partial_report(reports, monkeypatch):
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path.name == "optimized.slax":
            raise OSError("disk full")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(OSError, match="disk full"):
        save()
    assert list(reports.iterdir()) == []


def test_diff_fence_and_source_line_prefixes_are_preserved(reports):
    result = save(original_script="---old\n```\n", optimized_script="+++new\n````\n")
    report = Path(result["report_path"]).read_text()
    assert "Changed lines: +2 / -2" in report
    assert "`````diff\n" in report
    assert Path(result["diff_path"]).read_text() in report


def test_tool_is_available_without_device_access(reports, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Saving an optimization must not contact a device")

    monkeypatch.setattr(server.jmcp_client, "run_commands", forbidden)
    tools = asyncio.run(server.mcp.list_tools())
    tool = next(tool for tool in tools if tool.name == "save_slax_optimization")
    assert set(tool.inputSchema["required"]) == {
        "original_script", "optimized_script", "change_summary",
    }
    _, result = asyncio.run(server.mcp.call_tool(
        "save_slax_optimization",
        {
            "original_script": ORIGINAL,
            "optimized_script": OPTIMIZED,
            "change_summary": SUMMARY,
        },
    ))
    assert Path(result["report_path"]).is_file()
