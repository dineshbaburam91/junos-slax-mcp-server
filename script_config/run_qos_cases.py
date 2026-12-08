"""Run offline in a private Linux staging directory on a Junos device."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from qos_cases import build, CASES


here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--scale", action="store_true", help="also measure the modified 530-interface create")
args = parser.parse_args()
failures = []
with tempfile.TemporaryDirectory(dir=str(here)) as tmp:
    work = Path(tmp)
    original = "orig_openconfig-qos-interfaces.slax"
    fixed = "openconfig-qos-interfaces.slax"
    for script in (original, fixed):
        (work / script).symlink_to(here / script)
        (work / ("driver-" + script)).write_text(
            (here / "replay-create.slax").read_text().replace('import "' + fixed, 'import "' + script))
    for case, count in ([(c, 2) for c in CASES] + [("create", 32)]
                        + ([("create", 530)] if args.scale else [])):
        xml = work / "input.xml"
        build(here / "oc_qos_pr_fixed.conf", count, case).write(str(xml), encoding="utf-8")
        previous = None
        for script in ((fixed,) if count == 530 else (original, fixed)):
            command = [sys.executable, str(here / "measure_qos.py"), "slaxproc",
                       str(work / ("driver-" + script)), str(xml), "--expect", case]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            text = result.stdout.decode()
            print(case, count, script, text.strip(), flush=True)
            digest = re.search(r"sha256=([0-9a-f]{64})", text)
            if result.returncode or not digest or (previous and previous != digest.group(1)):
                failures.append((case, count, script))
            if digest:
                previous = digest.group(1)
if failures:
    sys.exit("Failed cases: " + repr(failures))
