#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
CALLER_DIR="$(pwd -P)"
DEVICE_FILE=""
MCP_CONFIG="$SCRIPT_DIR/.vscode/mcp.json"

usage() {
  cat <<EOF
Usage: $(basename "$0") -d <devices.json> [-c <vscode-mcp.json>]

Install and register the SLAX MCP server. If -d is supplied, also install the
Junos MCP device backend and verify its connection using the supplied inventory.

  -d  Optional Junos MCP device inventory (relative paths use the current directory)
  -c  VS Code MCP config to update (default: $MCP_CONFIG)
  -h  Show this help
EOF
}

while getopts ":d:c:h" opt; do
  case "$opt" in
    d) DEVICE_FILE="$OPTARG" ;;
    c) MCP_CONFIG="$OPTARG" ;;
    h) usage; exit 0 ;;
    :)
      echo "Error: -$OPTARG requires a value." >&2
      usage >&2
      exit 2
      ;;
    \?)
      echo "Error: unknown option -$OPTARG." >&2
      usage >&2
      exit 2
      ;;
  esac
done
shift $((OPTIND - 1))

if [ "$#" -ne 0 ]; then
  echo "Error: unexpected arguments: $*" >&2
  usage >&2
  exit 2
fi

if [ -z "${UV_BIN:-}" ]; then
  UV_BIN="$(command -v uv || true)"
fi
if [ -z "$UV_BIN" ]; then
  echo "Error: uv is required. Install uv, then rerun this script." >&2
  exit 1
fi

if [ -n "$DEVICE_FILE" ]; then
  if [[ "$DEVICE_FILE" != /* ]]; then
    DEVICE_FILE="$CALLER_DIR/$DEVICE_FILE"
  fi
  if [ ! -f "$DEVICE_FILE" ]; then
    echo "Error: device inventory not found: $DEVICE_FILE" >&2
    exit 1
  fi
  DEVICE_FILE="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve(strict=True))' "$DEVICE_FILE")"
  python3 - "$DEVICE_FILE" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as inventory:
    devices = json.load(inventory)
if not isinstance(devices, dict):
    raise SystemExit("Error: device inventory must contain a JSON object.")
PY
fi

if [[ "$MCP_CONFIG" != /* ]]; then
  MCP_CONFIG="$CALLER_DIR/$MCP_CONFIG"
fi
MCP_CONFIG="$(python3 -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$MCP_CONFIG")"
if [ -n "$DEVICE_FILE" ] && [ "$MCP_CONFIG" = "$DEVICE_FILE" ]; then
  echo "Error: MCP config path must not be the device inventory file." >&2
  exit 1
fi

echo "Installing SLAX MCP dependencies..."
(
  cd "$SCRIPT_DIR"
  unset VIRTUAL_ENV
  if [ -n "$DEVICE_FILE" ]; then
    "$UV_BIN" sync --locked --no-install-project --extra device
  else
    "$UV_BIN" sync --locked --no-install-project
  fi
)

if [ -n "$DEVICE_FILE" ]; then
  echo "Checking Junos MCP stdio connection and inventory..."
  (
    cd "$SCRIPT_DIR"
    unset VIRTUAL_ENV
    JUNOS_MCP_DEVICES="$DEVICE_FILE" "$UV_BIN" run --no-sync --extra device python -c '
import jmcp_client
tools = jmcp_client.list_tools()
required = {"execute_junos_command", "load_and_commit_config"}
missing = sorted(required.difference(tools))
if missing:
    raise SystemExit("Junos MCP connected, but required tools are missing: " + ", ".join(missing))
print("Junos MCP connected; required command and commit tools are available.")
'
  )
else
  echo "No -d inventory supplied; installing SLAX-only mode (device tools are not configured)."
fi

mkdir -p "$(dirname "$MCP_CONFIG")"
PROJECT_ROOT="$SCRIPT_DIR" \
DEVICE_FILE="${DEVICE_FILE:-}" \
MCP_CONFIG="$MCP_CONFIG" \
python3 <<'PY'
import json
import os
import tempfile
from pathlib import Path

config_path = Path(os.environ["MCP_CONFIG"])
project_root = Path(os.environ["PROJECT_ROOT"])
python_path = project_root / ".venv" / "bin" / "python"

if config_path.exists():
    with config_path.open(encoding="utf-8") as config_file:
        config = json.load(config_file)
else:
    config = {}

if not isinstance(config, dict):
    raise SystemExit("Error: MCP config must contain a JSON object.")
servers = config.setdefault("servers", {})
if not isinstance(servers, dict):
    raise SystemExit("Error: MCP config 'servers' value must be an object.")

server = servers.setdefault("junos-slax", {})
if not isinstance(server, dict):
    raise SystemExit("Error: existing 'junos-slax' MCP entry must be an object.")
env = server.setdefault("env", {})
if not isinstance(env, dict):
    raise SystemExit("Error: existing 'junos-slax' MCP env value must be an object.")
device_file = os.environ["DEVICE_FILE"]
if device_file:
    env["JUNOS_MCP_DEVICES"] = device_file
else:
    env.pop("JUNOS_MCP_DEVICES", None)
server.update(
    {
        "type": "stdio",
        "command": str(python_path),
        "args": ["main.py"],
        "cwd": str(project_root),
        "env": env,
    }
)

config_path.parent.mkdir(parents=True, exist_ok=True)
fd, temp_name = tempfile.mkstemp(prefix=f".{config_path.name}.", dir=config_path.parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as config_file:
        json.dump(config, config_file, indent=2)
        config_file.write("\n")
    os.replace(temp_name, config_path)
except Exception:
    os.unlink(temp_name)
    raise

print(f"Registered junos-slax MCP in {config_path}")
PY

if [ -n "$DEVICE_FILE" ]; then
  echo "Installation complete. Reload VS Code MCP servers to use the SLAX and Junos tools."
else
  echo "Installation complete. Reload VS Code MCP servers to use the SLAX tools."
fi
