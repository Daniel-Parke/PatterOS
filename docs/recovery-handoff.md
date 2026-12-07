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

## Compare boot observations during stock onboarding

Keep a private baseline packet captured before the separately approved reboot window. Use the same independently verified host alias and boot-generation encoding in both captures. If the baseline was never taken, leave the reboot outcome unverified. A historical baseline is expected. The current observation must still meet the existing freshness limit.

```bash
python3 -I -B scripts/recovery_handoff.py plan --evidence after.json --previous-evidence before.json
```

The optional `boot_comparison` object adds `state` and a fixed `reason` to the normal report. The recovery decision and its exit codes still describe the service handoff. An invalid baseline returns exit 2. Check `boot_comparison.state` explicitly when reviewing a reboot.

| Boot comparison | Operator decision |
| --- | --- |
| `same-generation` | Both packets report the same boot. A restarted service, regained connection or finished request may still be valid within that boot. Keep the reboot acceptance gate open. |
| `changed-generation` | Independently trusted observations establish a boot boundary between two post-unlock captures with verified mounts. Record the reboot observation separately. Verify the cause, local health, authenticated return and prior work outcome with their own evidence. |
| `unverified` | Hold the reboot conclusion. Check host identity, observation order and freshness, userspace, boot generation and mounts. If firmware selection or encrypted unlock needs attendance, use the approved local recovery path. |

## Record separate acceptance outcomes

Use an approved disposable stock account. Run the [Omarchy base preflight](omarchy-preflight.md) and independently check the actual picker, hotkey and after-login launcher if the review covers the desktop. Record the exact reviewed source and requested profile. An ordinary CPU path, an AMD or NVIDIA path, and an intentional optional-tool skip are valid choices. For selected hardware-dependent features record only observed evidence about the device, tool or driver. Mark skipped features explicitly and keep unavailable observations unknown. Preserve the owner's saved choices throughout.

| Evidence | Record or hold |
| --- | --- |
| Service readiness | Record local health and authenticated return separately. Keep graphical session, decrypted mounts and boot evidence separate from both. |
| Operator action | Record the exact operation, approval scope and request ID independently. `handoff-ready` asks for that review. If approval is missing, expired or revoked, hold any action. If the read itself is unavailable, record unknown. |
| Terminal disposition | `finished` means the supplied journal reports a terminal request. Inspect the original exact receipt to distinguish completed, failed and intentionally skipped. Missing, pending or conflicting receipts require reconciliation. A retry starts by looking up the same request in its original authority. An existing reservation or terminal receipt is a hold on executing it again. |
| Repeat and undo | In a separately approved disposable lifecycle, repeat the same reviewed transaction and compare its receipt and file bytes. For undo, use the original reviewed inventory and the [owned-file doctor](owned-file-doctor.md). Verify transaction-created files are absent, and separately verify pre-existing files, an unrelated synthetic sentinel and saved preferences are retained. Hold modified or uncertain ownership for review. |
