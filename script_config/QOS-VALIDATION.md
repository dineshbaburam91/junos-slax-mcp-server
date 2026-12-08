# OpenConfig QoS translation validation

## Result

On PTX10008, Junos 22.3X80-D49.89-EVO, both supplied translators passed
`/usr/bin/slaxproc --check`. The modified script completed the full PTX
**standalone replay** under a 4 GiB `RLIMIT_DATA`: 530 interface entries,
3,640 interface queue bindings, 4,211 transient changes, no translation
errors. The harness checked the physical scheduler binds against all 520
expected interface names, not just the first one.

| Input | Original peak RSS (KiB) | Modified peak RSS (KiB) | Result |
|---|---:|---:|---|
| Syntax check only | 17,788 | 16,528 | Both compiled |
| Create, first 2 interfaces | 23,424 | 19,732 | Identical result XML |
| Create, first 32 interfaces | 70,724 | 41,728 | Identical result XML |
| Create, all 530 interfaces | Not run | 712,656 | Modified completed; all expected binds present |

These are high-water resident sizes of fresh `slaxproc` processes on Linux,
not cumulative allocator bytes or the `cscript` process size. The memory
limit is enforced on data size; RSS is reported separately. The original
was not run at the previously failing scale on the shared device.

### Source comparison

The local [original](orig_openconfig-qos-interfaces.slax) has 666 `mvar`
declarations versus 264 in the [modified translator](openconfig-qos-interfaces.slax).
Examples include read-only forwarding-group names and queue references,
drop-profile threshold inputs, and the per-scheduler drop-profile-map
traversal. The change also removes unused bindings and changes some `:=`
expressions to `=`; it is not just a keyword substitution. Mutable
accumulators and values filled from candidate or committed state remain.
The owning component is the Junos UI OpenConfig QoS translation script; its
entry point consumes the commit-script delta and full candidate, reads
committed config via JCS RPC, and emits native class-of-service changes.

CodeLens did not supply the baseline (empty graph search, then OpenGrok
file-descriptor error). The comparison used the user-supplied original:
SHA-256 `3d92a4fb2bb3d150206cad04bd518e5f6a3f71cf2a2d6bfaafbf6bdb0fa23c01`;
modified: `0c42db162f556494d99fc12fbffbb8863b2648eb7947e8f4bbeb46059d3a2a5f`.
The installed translator matched neither hash and was not replaced.

## Cases and expected results

The [case generator](qos_cases.py) reads the [supplied configuration](oc_qos_pr_fixed.conf).
Every small case runs against both versions, requires the expected native
XML or diagnostic, and compares SHA-256 of the entire result XML.

| Case | Input change | Expected result |
|---|---|---|
| `create` | Physical + logical interfaces, IPv4/IPv6 DSCP sets, 7 forwarding groups/queues, input schedulers, ECN/WRED | Forwarding class, native scheduler, classifier and physical binds |
| `rewrite` | Add IPv4 and IPv6 remark actions | Both DSCP rewrite families generated for `be0` |
| `scheduler-modify` | Change AF1 weight from 4 to 9, with only the changed leaf in the delta | AF1 scheduler excess rate becomes 9 |
| `scheduler-weight`, `scheduler-queue` | Set WRR weight to 101 or reference unmapped queue 6 | Specific weight or queue diagnostic, respectively |
| `wred-invalid` | Set minimum threshold higher than maximum | Threshold ordering diagnostic |
| `ifl-output` | Attach physical output scheduling to `ae160.0` | Physical-interface-only diagnostic |
| `profile-create`, `profile-invalid` | Create static temporal queue profile; then test non-shared queue | Native temporal limit 100; invalid variant rejected |
| `profile-bind`, `bind-strict` | Bind to a non-STRICT policy or the fixture's STRICT policy | Native interface profile bind or specific STRICT diagnostic |
| `profile-queue-delete`, `profile-delete` | Delete one queue or one whole profile | Correctly keyed native delete at the corresponding level |
| `interface-delete` | Delete `ae160`, retain previous interface in committed snapshot | Native delete of `ae160` |
| `delete-qos` | Delete top-level QoS | Native class-of-service delete |

## Re-run without installing or committing anything

1. Copy the contents of this folder to a private temporary directory on a
   Linux PTX lab RE with Python 3.7+, `slaxproc`, and the Junos script imports.
   Do not copy the replay driver into the active translation directory.
2. From the temporary directory, run:

   ```sh
   python3 measure_qos.py check orig_openconfig-qos-interfaces.slax
   python3 measure_qos.py check openconfig-qos-interfaces.slax
   python3 run_qos_cases.py --scale
   ```

3. Expect exit status zero. Negative cases must emit their specified
   diagnostics, not merely exit without a crash. A missing native change,
   unexpected error, baseline mismatch or timeout fails the suite. Omit
   `--scale` for the short comparison. To inspect one input independently:

   ```sh
   python3 qos_cases.py scheduler-modify input.xml
   slaxproc --run -i input.xml replay-create.slax
   ```

## Positive delta for the changed WRED reads (not device-validated)

Start with `oc_qos_pr_fixed.conf` committed on a dedicated PTX with the
modified translator. `ECNProfile` starts at 1/2 percent and is referenced
by interface output queues. In a private candidate, `load set
/var/tmp/wred-percent-modify.set` and `commit check`. Both edits belong in
one candidate: applying the new minimum alone would exceed the old maximum.
The [overlay](wred-percent-modify.set) changes only the threshold leaves,
so the translator must read unchanged ECN and drop probability from the
full candidate. Compare the effective native drop profile against the
original translator on the same baseline: the thresholds must reflect 3/5
percent, ECN and probability must be unchanged, and interface bindings must
not disappear. This is a functional delta check, not the full-create memory
test. Discard the candidate, or restore the lab baseline if committed.

## Additional positive PTX case: shared profile unbind (not device-validated)

[shared-profile.set](shared-profile.set) is a standalone OpenConfig candidate,
not an overlay for the 530-interface fixture. Use a disposable PTX with the
matching OpenConfig model and modified translator, two provisioned physical
AE interfaces (`ae160`, `ae161`, or rename both throughout), and no conflicting
QoS bindings or native queue assignments. Save the initial lab baseline.

1. `configure private`, then `load set /var/tmp/shared-profile.set` and
   `commit check`. Commit this setup on the disposable lab so the next step
   exercises a real committed-state delta. Check both native interface binds
   and the shared AF1 scheduler's `buffer-size temporal 100` and `buffer-rate`.
2. Delete `openconfig-qos:qos interfaces interface ae160` and commit. The
   `ae161` bind and the shared scheduler's buffer settings must remain.
   Deleting only the profile leaf on `ae160` while it still uses the shared
   policy would create an invalid pairing; that is not this positive case.
3. Delete `openconfig-qos:qos interfaces interface ae161 output config buffer-allocation-profile`
   and commit. Now the last bind is gone: the generated scheduler buffer
   settings must be removed, but the scheduler policy and profile definition
   must remain.
4. For simultaneous unbind, reload and commit the setup; delete the
   `output config buffer-allocation-profile` leaf on **both** interfaces in
   the **same candidate**, then commit. Verify neither interface retains the
   profile, both retain the policy, and the shared buffer settings are gone.
   Restore the saved baseline.

## What remains before commit-path sign-off

Standalone `slaxproc` on this image does not register `jcs:open` or
`jcs:regex`. The [test driver](replay-create.slax) imports the actual
translator unchanged and supplies fixture-only JCS operations, including
snapshot-backed committed reads instead of live mgd RPCs. The generator is
for this fixture's limited syntax, not a Junos parser or schema validator.
Replay does not prove a live commit succeeds or cover every translator
branch. In particular it does not exercise MX/JNP branches, MPLS/DOT1P,
all policer/rate combinations, simultaneous shared-profile unbinds, or
native CoS conflicts from an existing customer configuration.

On a dedicated lab system running the target build and a verified copy of
the modified translator, start from a known committed QoS baseline, load
the fixture into a private candidate and run `commit check`. Verify the
translator was actually invoked, capture `cscript` peak data size/RSS and
diagnostics, and compare the resulting native CoS configuration to the
expected bindings. Discard the private candidate. Do not treat syntax
validation, an unchanged candidate, or a run of the installed stock script
as confirmation of the original commit-path fix.
