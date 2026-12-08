# Junos SLAX MCP Server

An MCP server for Junos automation. It answers questions about Junos XML RPCs
and SLAX, generates SLAX script drafts grounded in reference material, and can
optionally validate or deploy scripts to Junos devices through
[junos-mcp-server](https://github.com/Juniper/junos-mcp-server).

## What it can do

- Search Junos XML RPC and SLAX references and return relevant passages.
- Answer questions with supporting reference passages and citations.
- Generate starter scripts for `op`, `commit`, `event`, and `snmp` use cases.
- Optionally validate scripts on a device with `slaxproc --check`.
- Optionally install and commit scripts on a device; run an `op` script after
  deployment when requested.

The generated scripts are drafts. Review them for your Junos version and
requirements, then validate them before deployment.

## Install

You need Python 3.11 or later and [`uv`](https://docs.astral.sh/uv/). If `uv`
is not installed, follow its [installation instructions](https://docs.astral.sh/uv/getting-started/installation/).

1. Get the project and enter its directory:

   ```sh
   git clone https://github.com/dineshbaburam91/junos-slax-mcp-server.git
   cd junos-slax-mcp-server
   ```

2. Run the installer:

   ```sh
   ./install.sh
   ```

The server downloads remote sources once into a local cache and indexes PDFs
in `docs/` and SLAX samples in `samples/` directly:

| id | kind | source |
|----|------|--------|
| `xml-hierarchy` | pdf | Day One: Navigating the Junos XML Hierarchy |
| `automation-reference` | pdf | This Week: Junos Automation Reference |
| `slax-manual` | html | [libslax SLAX Language Manual](https://juniper.github.io/libslax/slax-manual.html) |
| `libslax-wiki` | wiki | [libslax wiki](https://github.com/Juniper/libslax/wiki) |
| `local-translation-scripts` | local-pdf | `docs/TranslationScripts.pdf` |
| `sample-<path>` | local-slax | `.slax` files under `samples/` |

Other PDF files added under `docs/` (including subfolders) are indexed
automatically. Their document IDs use a normalized version of their relative
file path, prefixed with `local-`.

Place UTF-8 `.slax` examples in `samples/`, including its `op/`, `commit/`,
`event/`, `snmp/`, or `translation/` subfolders. Each sample has an ID based
on its relative path, such as `sample-commit-license-check` for
`samples/commit/license-check.slax`. Restart the server after adding or
changing files: the catalog is discovered at startup and loaded documents are
cached in memory. Search results and script-generation references can cite
matching samples; `read_pages` returns the indexed script text.

### Enable Junos device tools (optional)

The assistant calls these for you; you rarely invoke them directly.

- `generate_slax_script(scenario, script_type?, max_references?)` — **primary tool.**
  Returns a ready-to-complete SLAX scaffold (op / commit / event / snmp /
  translation) with the correct boilerplate, install notes, and grounding
  passages from the docs and samples. The script type is inferred from the
  scenario if not given. It also saves the scaffold and returns its absolute
  `scaffold_path`.
- `save_slax_script(script, script_name?)` — saves the completed script text
  separately and returns its absolute `path`. After adapting a scaffold, the
  assistant should call this tool and share the path with the user.
- `search_docs(query, doc_id?, max_results?)` — ranked passage search across
  remote sources, local PDFs in `docs/`, and SLAX files in `samples/`.
- `answer_context(question, max_results?)` — supporting passages + citations for a question.
- `read_pages(doc_id, start_page, end_page?)` — raw text of specific sections.
- `list_documents()` — list sources, section counts, and any load errors.

### Local optimization reports

After optimizing a script, the assistant calls
`save_slax_optimization(original_script, optimized_script, change_summary, script_name?)`
and shares the returned `report_path`. The MCP server instructions require this
step after every optimization, including manually authored changes.

Each call automatically creates a unique local folder under
`~/junos-slax-generated/optimizations/` containing:

- `report.md` — a readable change summary and the complete unified diff.
- `original.slax` and `optimized.slax` — the exact before/after versions.
- `changes.diff` — a separately reusable patch.

Open `report.md` in VS Code, optionally using Markdown Preview. No canvas,
dashboard, or browser server is required. Earlier reports are never overwritten.
Saving an unchanged script explicitly reports that there are no differences.
Write failures are returned as errors rather than claiming that a report exists.

This tool records changes; it does not perform optimization, syntax checking,
equivalence testing, benchmarking, or deployment. Test results may be described
in the summary only when actually measured. Reports and script snapshots can
contain sensitive data: newly created report folders/files are private on POSIX
and remain on the MCP server's machine until you remove them. If the MCP server
runs remotely, these files are local to that server, not automatically downloaded
to the editor's machine.

The server creates `~/junos-slax-generated/` on the first save.
Scaffolds and completed scripts from all server sessions are stored there with
unique names, so saves do not overwrite earlier files. They remain until you
delete them; this scratch directory is not automatically cleaned up or
indexed as samples. On POSIX systems, newly created directories and files are
restricted to the current user. Previously saved files in
`~/Documents/junos-slax-generated/` or the system temporary directory are not
moved. The saved scaffold is not the final assistant-adapted
script; saving the latter requires `save_slax_script`.

### Device tools (via junos-mcp-server)

These call [junos-mcp-server](https://github.com/Juniper/junos-mcp-server) as an
MCP client over stdio — they do not re-implement device connectivity.

- `validate_slax_on_device(script, router, script_name?)` — writes the script to
  `/var/tmp/junos-slax/check` and runs `/usr/libexec/ui/slaxproc --check` on the device.
- `deploy_slax_script(script, router, script_type, script_name?, run?, op_args?, commit_comment?)`
  — validates, installs into the per-type scripts directory, commits the matching
  `set system scripts ... file` (or event-options) statement, and optionally runs
  an op script.
- `check_device_connectivity()` — confirms junos-mcp-server launches and lists its tools.

`router` must be a device name defined in the junos-mcp-server `devices.json`.

## Connect to a Junos device and validate / run a script

Device access is delegated to [junos-mcp-server](https://github.com/Juniper/junos-mcp-server)
(PyEZ/NETCONF under the hood). This server launches it over stdio and calls its
tools, so you only configure the device inventory in **one** place: the
junos-mcp-server `devices.json`.

### 1. Point at junos-mcp-server and its inventory

| env var | default | purpose |
|---------|---------|---------|
| `JUNOS_MCP_DIR` | _(unset)_ | run jmcp from a local dev checkout instead of the installed package |
| `JUNOS_MCP_DEVICES` | `devices.json` | inventory file (absolute, or resolved against the installed jmcp package) |
| `JUNOS_MCP_CMD` | _(unset)_ | full launch command override (shell-split) |

By default the installed `junos-mcp-server` console script is launched over
stdio, so no path needs to be hardcoded.

> **Security — keep credentials out of the chat/model.** Put passwords and SSH
> keys only in `devices.json` (or a key file on disk). Never paste a password or
> a private key into an assistant prompt. To run against a device, share only
> the **device name** (the JSON key) and confirm it is a lab/non-production box.

Create the inventory where the tools can find it and point at it with an
absolute path:

```sh
./install.sh -d /absolute/path/to/devices.json
```

Relative inventory paths are resolved from the directory where you run the
installer. The installer checks that the device backend exposes the required
tools; it does not log in to or change a router. The inventory is not copied
into this repository.

By default, the installer updates this project's `.vscode/mcp.json`. To update
a different VS Code MCP configuration, pass its path with `-c`:

```sh
./install.sh -c /path/to/mcp.json
```

Run `./install.sh -h` to see all installer options. After installation, reload
VS Code's MCP servers again to apply the updated configuration. Use device
tools only with systems you are authorized to manage.

## Use

Once registered, ask your MCP client to do things such as:

- “Explain how the `get-interface-information` RPC is used in SLAX.”
- “Write an op script that lists interfaces that are down.”
- “Generate a commit script that warns when an interface has no description.”
- “Validate this SLAX script on lab1.”

The repository includes a small commit-script example at
[`script_config/hello-world.slax`](./script_config/hello-world.slax). It emits
a `Hello World!` warning during a commit. To use it, copy it to
`/var/db/scripts/commit/hello-world.slax` on the device and configure:

```text
set system scripts commit file hello-world.slax
```

Commit scripts run during subsequent commits. Review the example and validate
it on the target Junos release before use.

## MCP tools

| Tool | Purpose |
|---|---|
| `generate_slax_script` | Create a script scaffold and retrieve relevant references. |
| `save_slax_optimization` | Save both script versions and a local summary/diff report after optimization. |
| `search_docs` | Search the indexed Junos and SLAX sources. |
| `answer_context` | Retrieve supporting passages for a question. |
| `read_pages` | Read a section or page from a source. |
| `list_documents` | List sources and their load status. |
| `validate_slax_on_device` | Check a script on a configured device. |
| `deploy_slax_script` | Validate, install, and commit a script; optionally run an op script. |
| `check_device_connectivity` | Check the optional Junos MCP backend and its tools. |

- `run_output` is the text the SLAX script emitted (its `<output>` / results).
- If validation fails, `deployed` is `false`, nothing is committed, and the
  failing `validation` block is returned.
- `commit` / `event` / `snmp` / `translation` scripts are installed and
  committed but not run (commit and translation scripts run during commit;
  event scripts run on their trigger).

## Reference sources

The server downloads and caches these sources when needed:

- *Day One: Navigating the Junos XML Hierarchy*
- *This Week: Junos Automation Reference*
- [libslax language manual](https://juniper.github.io/libslax/slax-manual.html)
- [libslax wiki](https://github.com/Juniper/libslax/wiki), including SLAX 1.1
  material
- [Junoscriptorium SLAX examples](https://github.com/Juniper/junoscriptorium)

The default cache is `~/.cache/junos-slax-mcp`. Set
`JUNOS_SLAX_CACHE_DIR` to use another directory.

## Development and tests

Run the server manually for a startup check:

```sh
uv run python main.py
```

It uses MCP over stdio and waits for a client connection.

Run the automated tests with:

```sh
uv sync
uv run pytest
```

The offline device-tool tests use a fake Junos MCP server and do not contact a
router. The reference-pipeline tests download source material and are skipped
when the sources are unreachable.

## Optional device backend settings

The device backend can be configured through:

- `JUNOS_MCP_DEVICES` — device inventory path.
- `JUNOS_MCP_DIR` — local `junos-mcp-server` checkout, when using one.
- `JUNOS_MCP_CMD` — override the command used to launch the backend.

The installer configures the inventory path when `-d` is supplied.
