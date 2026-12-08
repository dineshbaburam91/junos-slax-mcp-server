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

   The installer creates the project environment, installs dependencies, and
   adds or updates the `junos-slax` server entry in `.vscode/mcp.json`. Existing
   MCP server entries are preserved.

3. Reload VS Code's MCP servers. The SLAX documentation, search, and script
   generation tools are then available without device access.

### Enable Junos device tools (optional)

To validate or deploy scripts on a device, first create a device inventory for
`junos-mcp-server` and keep its credentials in that file, not in chat or source
control. Run the installer with the inventory path:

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
| `search_docs` | Search the indexed Junos and SLAX sources. |
| `answer_context` | Retrieve supporting passages for a question. |
| `read_pages` | Read a section or page from a source. |
| `list_documents` | List sources and their load status. |
| `validate_slax_on_device` | Check a script on a configured device. |
| `deploy_slax_script` | Validate, install, and commit a script; optionally run an op script. |
| `check_device_connectivity` | Check the optional Junos MCP backend and its tools. |

Script validation, deployment, and connectivity checks require the optional
device backend and a device inventory. The reference and script-generation
tools work without device access.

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
