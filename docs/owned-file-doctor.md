# Check owned files offline

Use the standalone doctor to compare a reviewed inventory with a quiescent local directory on Linux. Bring the manifest and its exact SHA-256 from an independently reviewed release or handoff. Verify the intended root separately. Keep the original expected hashes when investigating drift. A manifest generated from the files under investigation cannot establish their earlier ownership or contents.

```bash
python3 -I -B scripts/owned_file_doctor.py --root /absolute/path/to/overlay \
  --manifest /absolute/path/to/reviewed.json --manifest-sha256 TRUSTED_SHA256
```

The version 1 manifest records relative file names, exact byte counts and SHA-256 digests. For example, the following describes a reviewed package that owns one empty marker file:

```json
{"schema":1,"files":{"share/marker":{"bytes":0,"sha256":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"}}}
```

By default, the checker reads only listed files. Repeat `--path` to review a subset or a suspected extra path. An unlisted path is `unowned` for this manifest. The checker does not look it up on disk or enumerate the directory. Scope a manifest to one local filesystem root. Paths use canonical components made from ASCII letters, digits, dots, underscores and hyphens, with no empty components or traversal. Symlinks, multiply linked files, special files and nested mounts below the root are held. Absolute path inputs cannot traverse symlinks. The checker requires Linux procfs to verify the opened file and mount.

| Output | Meaning |
| --- | --- |
| `match` | Exact byte count and SHA-256 match the reviewed entry. |
| `missing` | A listed path or its parent directory is absent under the reviewed root. |
| `changed` | A safely opened file differs in size or digest. |
| `unsafe` / `unstable` | A path crosses the permitted scope, has an unexpected type, or changed while being checked. |
| `unverified` | The root or required filesystem evidence was unavailable. |
| `unowned` | An explicitly requested path falls outside this manifest's ownership evidence. |

The JSON report carries `schema: 1`, `mode: read-only` and `authority: none`. Exit 0 means every selected file matched. Exit 1 means review. Exit 2 means invalid inputs or an unreadable or unverified manifest. Outputs contain selected relative names, without absolute paths, file contents or observed hashes. Treat reports with confidential names as local data. The checker allows a 64 KiB manifest, at most 128 entries and at most 16 MiB declared across those files.

This check supplies evidence for manual review. It writes no ledger, repairs no files and grants no mutation authority. It does not establish modes, permissions, process state or snapshot consistency. Review upstream-managed files with the [pacman package queries](https://man.archlinux.org/man/pacman.8.en). The doctor covers independently inventoried files outside pacman's ownership records. Use [Omarchy base preflight](omarchy-preflight.md) and the [recovery handoff](recovery-handoff.md) for their separate checks.
