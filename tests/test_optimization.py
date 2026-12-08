import asyncio
import subprocess

import pytest

import server


NAMED_RPC = """version 1.0;
ns jcs = "http://xml.juniper.net/junos/commit-scripts/1.0";
ns jqos = "http://yang.juniper.net/openconfig/augment/qos";
function jcs:getDropActionSR($policer_name) {
    var $rpc = <get-configuration junos-model="junos-model" inherit="defaults"> {
        <configuration> {
            <policers xmlns="http://yang.juniper.net/openconfig/augment/qos"> {
                <policer>;
            }
        }
    }
    var $cfg = jcs:execute($connection, $rpc);
    for-each ($cfg/jqos:policers/jqos:policer) {
        if (jqos:name == $policer_name) {
            result jqos:config;
        }
    }
}
"""


def test_keyed_rpc_proposal_and_patch(tmp_path):
    result = server.suggest_slax_optimizations(NAMED_RPC, "qos.slax")
    expected = NAMED_RPC.replace(
        "<policer>;", "<policer> { <name> $policer_name; }",
    )
    assert result["candidate_script"] == expected
    assert result["candidate_origin"] == "static_keyed_rpc_proposal"
    assert result["changed"] is True
    findings = result["findings"]
    assert findings[0]["kind"] == "broad_rpc"
    assert findings[0]["line"] == 8
    assert result["deployment_allowed"] is False
    assert result["validation"] == {
        "syntax": "not_run",
        "functional_equivalence": "not_verified",
        "memory_savings": "not_measured",
    }
    (tmp_path / "qos.slax").write_text(NAMED_RPC)
    subprocess.run(
        ["git", "apply", "--no-index", "-"],
        input=result["diff"], text=True, cwd=tmp_path, check=True,
        capture_output=True,
    )
    assert (tmp_path / "qos.slax").read_text() == expected


def test_comments_strings_and_unrelated_xml_are_not_rewritten():
    source = """version 1.0;
/* function jcs:fake($policer_name) {
    var $rpc = <get-configuration> { <policer>; }
    expr jcs:execute($connection, $rpc);
    if (jqos:name == $policer_name) {}
    copy-of $tree;
} */
match / {
    var $text = "copy-of jcs:execute { <policer>; }";
    <policer>;
}
"""
    result = server.suggest_slax_optimizations(source)
    assert result["candidate_script"] == source
    assert result["findings"] == []
    assert result["diff"] == ""
    assert result["candidate_origin"] == "no_supported_rewrite"


@pytest.mark.parametrize("source", [
    NAMED_RPC.replace("jqos:name == $policer_name", "jqos:other == $policer_name"),
    NAMED_RPC.replace("<policer>;", "<policer> { <name> $policer_name; }"),
    NAMED_RPC.replace("get-configuration", "get-interface-information"),
])
def test_unsupported_patterns_stay_unchanged(source):
    result = server.suggest_slax_optimizations(source)
    assert result["changed"] is False
    assert result["diff"] == ""


def test_xml_copies_and_repeated_rpcs_are_suggestions_only():
    source = """version 1.0;
match / {
    var $first = jcs:execute($connection, $rpc);
    var $second = jcs:execute($connection, $rpc);
    var $tree = { copy-of $first; }
}
"""
    result = server.suggest_slax_optimizations(source)
    assert {item["kind"] for item in result["findings"]} == {
        "xml_copy", "repeated_rpc_sites",
    }
    assert result["changed"] is False


def test_multiple_functions_produce_all_edits():
    source = NAMED_RPC + NAMED_RPC.replace("getDropActionSR", "getDropActionTR")
    result = server.suggest_slax_optimizations(source)
    assert result["candidate_script"].count("<name> $policer_name;") == 2
    assert sum(item["kind"] == "broad_rpc" for item in result["findings"]) == 2


def test_caller_candidate_preserves_eof_and_patch_applies(tmp_path):
    original = "version 1.0;\nmatch / { <output> 'first'; }"
    candidate = "version 1.0;\nmatch / { <output> 'second'; }"
    result = server.suggest_slax_optimizations(original, "sample.slax", candidate)
    assert result["candidate_origin"] == "caller_supplied"
    assert result["candidate_script"] == candidate
    assert "\\ No newline at end of file" in result["diff"]
    path = tmp_path / "sample.slax"
    path.write_text(original)
    subprocess.run(
        ["git", "apply", "--no-index", "-"],
        input=result["diff"], text=True, cwd=tmp_path, check=True,
        capture_output=True,
    )
    assert path.read_text() == candidate
    assert result["validation"]["functional_equivalence"] == "not_verified"


@pytest.mark.parametrize("source", ["", "/* unterminated", 'match / { "bad', "match / {"])
def test_invalid_source_is_explicit_error(source):
    with pytest.raises(ValueError):
        server.suggest_slax_optimizations(source)


def test_limits_and_candidate_errors():
    with pytest.raises(ValueError, match="1 MiB"):
        server.suggest_slax_optimizations(" " * (1024 * 1024) + "x")
    with pytest.raises(ValueError, match="filename"):
        server.suggest_slax_optimizations(NAMED_RPC, "../qos.slax")
    with pytest.raises(ValueError, match="candidate_script"):
        server.suggest_slax_optimizations(NAMED_RPC, candidate_script="")


def test_mcp_registration_and_no_device_access(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Review-only analysis contacted a device")

    monkeypatch.setattr(server.jmcp_client, "run_command", forbidden)
    monkeypatch.setattr(server.jmcp_client, "run_commands", forbidden)
    result = server.suggest_slax_optimizations(NAMED_RPC)
    assert result["changed"] is True
    tools = asyncio.run(server.mcp.list_tools())
    tool = next(tool for tool in tools if tool.name == "suggest_slax_optimizations")
    assert tool.inputSchema["required"] == ["script"]
