# Optional capacity report v1

The capacity report is a private, read-only observation. Keep installed capability evidence and individual workload qualification receipts separately. Supply the SHA-256 of the exact readiness profile bytes in the check context. A profile producer or profile schema is outside this checker's scope. Report CPU availability independently of GPU observations.

## Producer and consumer inputs

- [Capacity schema](capacity-v1.schema.json) defines the report and a separate check context in `$defs.context`. All objects are closed. Use lowercase hexadecimal opaque references generated outside the report. Never derive references from a username, hostname or endpoint. The runner generation must change when the independently verified runner process or its execution boundary changes.
- The consumer supplies the expected runner, generation, readiness digest, scratch volume reference, evaluation time, required headroom and route from independent sources. A report cannot supply its own expected context. The scratch reference identifies the selected workload volume, and a volume's free-space observation supplies no proof of write access. Workload, permission and execution-identity qualification remain independent gates.
- A runner-scoped measurement must describe the actual execution scope, including any known CPU quotas, affinity, memory limits, the selected scratch volume and the exact observed GPU. CPU millicores describe effective CPU capacity. The pressure value describes a separate observation in basis points with its metric and window. Preserve the distinction between CPU utilization and Linux PSI stalls. A consumer selects a metric, window and threshold explicitly. RAM and dedicated GPU memory are in MiB, and scratch is in bytes.
- A measured zero is valid. Missing, unavailable, unsupported and absent observations should use the appropriate non-measured state and reason. They have no numeric value. Use `unavailable` with `not-observed` when collection was omitted, or `visibility-denied` when scope prevents observation. Host or sandbox reports remain useful evidence for review. Only a matching runner-scope report clears this check.
- The owner declares availability and reserves. Report known reserves explicitly, including zero. Null represents an unknown reserve, which holds a check for that resource. Report headroom before subtracting these owner reserves. Resource values at exactly requirement plus reserve pass. GPU memory and a provider route are required only when the independent context requests them. A GPU check compares the exact independently supplied qualification digest, which binds the observed device and runtime. A CPU check ignores GPU measurements and qualification.
- Use integer UTC Unix seconds. A required resource and CPU pressure sample must be at most 60 seconds old at the supplied evaluation time. Future timestamps hold. Owner and required route windows use their own observed and expiry times, inclusive at observation and exclusive at expiry. Copying a report does not refresh a timestamp. A verified required route must match the exact independently supplied receipt digest. Installed, configured, or consented routes do not clear the verified-route check.
- A scratch write checks access to one location. Collect separate evidence for current free space, project access, GPU access and execution authority.

## Fixture validator

From the reviewed checkout, run the standard-library checker with two explicitly selected local JSON files:

```sh
python3 -B scripts/capacity_report.py report.json context.json
```

Use `python` on Windows. The checker emits one JSON result with `schema: 1`, `mode: evidence-only`, `result`, `reason` and `authority: none`. Exit 0 means `consistent` with a null reason. Exit 1 means `held` with the first typed reason. Identity and scope are checked before owner availability, then capacity, CPU pressure, and required route. Exit 2 means `invalid` for malformed or unreadable input. Output omits the submitted references, paths and raw data. This tool checks supplied evidence only. The consumer still needs independently verified provenance, current permission and ownership, and its own decision about assigning work.

For an offline rehearsal, use the fixture helper in
[test_capacity_report.py](../../tests/test_capacity_report.py) to see a complete
report and independent check context. The checks below exercise supplied
evidence with no probes, network traffic, service management or enrollment.
The isolation test runs the CLI using only its two modules and the Python
standard library.

```sh
python3 -B -m unittest discover -s tests -p test_capacity_report.py -v
python3 -I -S -B -m unittest discover -s tests -p test_capacity_isolation.py -v
```
