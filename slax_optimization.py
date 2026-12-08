"""Static memory-optimization proposals; never execute or rewrite source files."""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass


_TOKEN = re.compile(
    r"(?P<space>\s+)|(?P<comment>/\*.*?\*/)|"
    r"""(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|"""
    r"(?P<variable>\$[A-Za-z_][\w.-]*)|"
    r"(?P<name>[A-Za-z_][\w.:-]*)|(?P<symbol>==|!=|.)",
    re.DOTALL,
)
_MAX_BYTES = 1024 * 1024


@dataclass(frozen=True)
class _Token:
    value: str
    start: int
    end: int


def _tokens(script: str) -> list[_Token]:
    tokens = []
    for match in _TOKEN.finditer(script):
        if match.lastgroup in ("space", "comment"):
            continue
        if match.group() in ("'", '"'):
            raise ValueError("Unterminated quoted string")
        tokens.append(_Token(match.group(), match.start(), match.end()))
    for left, right in zip(tokens, tokens[1:]):
        if left.value == "/" and right.value == "*":
            raise ValueError("Unterminated block comment")
    return tokens


def _brace_pairs(tokens: list[_Token]) -> dict[int, int]:
    stack: list[int] = []
    pairs = {}
    for index, token in enumerate(tokens):
        if token.value == "{":
            stack.append(index)
        elif token.value == "}":
            if not stack:
                raise ValueError("Unbalanced braces in script")
            pairs[stack.pop()] = index
    if stack:
        raise ValueError("Unbalanced braces in script")
    return pairs


def _validate_source(script: str, field: str) -> None:
    if not script.strip():
        raise ValueError(f"{field} must not be empty")
    if len(script.encode("utf-8")) > _MAX_BYTES:
        raise ValueError(f"{field} must not exceed 1 MiB")


def suggest_optimizations(
    script: str,
    script_name: str,
    candidate_script: str | None = None,
) -> dict[str, object]:
    """Return heuristics and an explicitly unvalidated candidate/diff."""
    _validate_source(script, "script")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.slax", script_name):
        raise ValueError("script_name must be a simple .slax filename")
    tokens = _tokens(script)
    pairs = _brace_pairs(tokens)
    values = [token.value for token in tokens]
    findings: list[dict[str, object]] = []
    edits: list[tuple[int, int, str]] = []

    def finding(index: int, kind: str, message: str, proposal: str) -> None:
        findings.append({
            "kind": kind,
            "line": script.count("\n", 0, tokens[index].start) + 1,
            "evidence": message,
            "suggestion": proposal,
            "status": "static_candidate_not_profiled",
        })

    for index, value in enumerate(values):
        if value == "copy-of":
            finding(
                index, "xml_copy",
                "copy-of constructs copied XML nodes when this path executes.",
                "Check whether consumers require a copy. A direct node-set binding "
                "can avoid a temporary tree only if node identity, namespaces, "
                "root/parent axes, ordering, and mutation semantics remain equivalent.",
            )
        if value == "function" and index + 3 < len(tokens):
            body_start = index + 2
            while body_start < len(tokens) and values[body_start] not in ("{", ";"):
                body_start += 1
            if body_start not in pairs:
                continue
            body_end = pairs[body_start]
            body = values[body_start:body_end]
            params = {
                token for token in values[index + 2:body_start]
                if re.fullmatch(r"\$[A-Za-z_][\w.-]*_name", token)
            }
            if "jcs:execute" not in body or "get-configuration" not in body:
                continue
            for param in sorted(params):
                list_name = param[1:-5]
                has_name_check = any(
                    body[pos].split(":")[-1] == "name"
                    and body[pos + 1] in ("=", "==")
                    and body[pos + 2] == param
                    for pos in range(len(body) - 2)
                )
                if not has_name_check:
                    continue
                for pos in range(body_start, body_end - 3):
                    if values[pos:pos + 4] != ["<", list_name, ">", ";"]:
                        continue
                    # Restrict draft edits to an enclosing get-configuration RPC.
                    enclosing = [
                        opening for opening, closing in pairs.items()
                        if body_start < opening < pos < closing <= body_end
                        and "get-configuration" in values[max(body_start, opening - 16):opening]
                    ]
                    if not enclosing:
                        continue
                    finding(
                        pos, "broad_rpc",
                        f"{values[index + 1]} requests an unkeyed <{list_name}> "
                        f"and later compares a name to {param}.",
                        "Propose a keyed RPC to reduce returned XML and scanning. "
                        "Confirm this is a list key in the target schema and that "
                        "filtered RPCs preserve ancestor inactive markers, defaults, "
                        "inheritance, error behavior, and candidate database context. "
                        "Do not replace it with a retained global cache without "
                        "measuring peak memory.",
                    )
                    start, end = tokens[pos].start, tokens[pos + 3].end
                    replacement = f"<{list_name}> {{ <name> {param}; }}"
                    edits.append((start, end, replacement))

    execute_calls = sum(
        values[index:index + 2] == ["jcs:execute", "("]
        for index in range(len(values) - 1)
    )
    if execute_calls > 1:
        first = values.index("jcs:execute")
        finding(
            first, "repeated_rpc_sites",
            f"{execute_calls} static jcs:execute call sites; not a runtime call count.",
            "Profile call frequency and response sizes. Reuse a response only "
            "within an equivalent database snapshot and scope; caching can "
            "increase retained memory and change RPC error/timing behavior.",
        )

    if candidate_script is not None:
        _validate_source(candidate_script, "candidate_script")
        _brace_pairs(_tokens(candidate_script))
        candidate = candidate_script
        origin = "caller_supplied"
    else:
        candidate = script
        for start, end, replacement in sorted(set(edits), reverse=True):
            candidate = candidate[:start] + replacement + candidate[end:]
        origin = "static_keyed_rpc_proposal" if edits else "no_supported_rewrite"

    diff_lines = difflib.unified_diff(
        script.splitlines(keepends=True),
        candidate.splitlines(keepends=True),
        fromfile=f"a/{script_name}",
        tofile=f"b/{script_name}",
    )
    diff = "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in diff_lines
    )
    return {
        "script_name": script_name,
        "source_sha256": hashlib.sha256(script.encode()).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate.encode()).hexdigest(),
        "findings": findings,
        "candidate_origin": origin,
        "candidate_script": candidate,
        "diff": diff,
        "diff_format": "unified",
        "changed": candidate != script,
        "deployment_allowed": False,
        "validation": {
            "syntax": "not_run",
            "functional_equivalence": "not_verified",
            "memory_savings": "not_measured",
        },
        "required_tests": [
            "Syntax-check both scripts on the target Junos release.",
            "Compare original/candidate ordered output, diagnostics, and resultant "
            "native config for create, modify, delete, delete_value, and no-op.",
            "Cover missing dependencies, inactive ancestors/leaves, defaults, "
            "inheritance, and partial delta/full-configuration context.",
            "For keyed RPC proposals, verify key namespace/schema, filtered versus "
            "unfiltered responses, absent objects, and RPC errors in the same snapshot.",
            "Measure repeated successful workloads with identical input, database "
            "state, runtime extensions, and profiling settings; compare peak RSS "
            "and reject functional or performance regressions.",
        ],
        "guidance": (
            "Review-only proposals, not proven safe optimizations. No files or "
            "device state were changed. Do not deploy or claim a memory reduction "
            "until equivalence tests and real workload measurements pass. "
            "If no rewrite is supported, leave the script unchanged and use the "
            "findings to author a candidate_script for a subsequent diff. "
            "This lexical analysis does not resolve imports, aliases, schema, "
            "or runtime control/data flow; it is not a SLAX parser."
        ),
    }
