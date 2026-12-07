# Review a recovery handoff offline

Run the checker from a reviewed PatterOS checkout on Linux with Python 3.11 or newer. It reads one local redacted JSON file and prints a comparison. Use it to review supplied recovery evidence for a proposed coordinator or to exercise synthetic evidence during planning. The v1.5 installer and uninstaller remain separate.

```bash
python3 -I -B scripts/recovery_handoff.py plan --evidence packet.json
```

| Exit | Meaning |
| --- | --- |
| 0 | Supplied evidence reports both local health and authenticated return, or describes a handoff ready for independent review. |
| 1 | Stop at the reported decision. This includes a deliberate stop, an attended boot or unlock, a connectivity check, reconciliation, or a missing prerequisite. |
| 2 | The file is unreadable or its schema is invalid. Correct the packet at its source. |

The checker validates the supplied record. It cannot establish the identity of the observer or grant approval. It does not query the host or a service manager, issue a restart, install a service, or read a credential store. Keep the packet and any handoff private. Identifiers should be opaque aliases with no real hostnames, usernames, endpoints or file paths.

## Packet and observation boundaries

Use integer UTC Unix seconds. The top-level fields are `schema`, `observed_at`, `host`, `boot`, `service`, `attempt` and `approval`. Schema 2 adds `graphical_session`, which can be null when the observer is unavailable. The complete field sets and a runnable synthetic example are in the [checked-in fixtures](../tests/test_recovery_handoff.py).

- Check boot generation, decrypted mounts, effective unit, scope and revision independently. Firmware selection and disk unlock require attended recovery. A compositor-observed lock and manager-observed graphical absence are distinct and must refer to the current post-unlock boot. A missing, conflicting or stale observation stays unknown. Output from a healthy service cannot establish graphical independence.
- Record desired service state and local health separately from authenticated return. Respect a deliberate stop. Before a retry, reconcile any pending or uncertain request in the original authority's journal. Check the original result before closing the incident.
- Use `approval: null` if no independent restart approval exists. An active approval must match the exact host alias, boot, unit target, revision and unused request. Observation age is at most 120 seconds and the approval interval at most 300 seconds. The fields are claims to compare. A future independently authorized service manager would still need to recheck the approval, revision and outstanding work before acting.
- Retain a reviewed backup and an attended recovery route. Application data restore and a controlled post-boot recovery rehearsal have separate acceptance gates.

Run the synthetic CLI and boundary tests with `python3 -B -m unittest discover -s tests -p test_recovery_handoff.py -v`.
