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

## Produce the manifest from reviewed source

Pacman is the source for installed package ownership. Omarchy's theme and dotfile hooks define where user additions may live. An Omarchy-managed location or an unclaimed pacman path supplies no claim that PatterOS created a file. [Pacman queries](https://man.archlinux.org/man/pacman.8.en#_query_options_apply_to_q) · [Omarchy themes](https://omarchy.org/manual/making-your-own-theme/) · [Omarchy dotfiles](https://omarchy.org/manual/dotfiles/)

1. Start with the verified release source and an explicit allowlist of paths it intends to deliver as ordinary files. For each destination root, record the reviewed root mapping, exact source or bundle pin and selected role separately from the JSON. Hold a path if its root or owner is uncertain, if it is already claimed by a package, or if it collides with an existing file whose ownership cannot be established. A matching byte sequence alone grants no ownership.
2. Render the allowlisted files into a clean staging tree with the same reviewed inputs the delivery would use. Derive byte counts and SHA-256 from those exact staged bytes before installation. If a file depends on account-local inputs, review them separately and derive its digest locally. Keep the account paths and values out of portable evidence. Include only delivered files. Owner preferences, generated upstream files and shared directories stay outside the manifest.
3. Emit one version 1 manifest per root. Retain the exact manifest bytes and its SHA-256 with the reviewed release and root mapping before touching the target. Give the reviewer the pin through an independent trusted handoff. Keep the expected hashes through subsequent diagnosis. A delivery receipt must prove what a future approved transaction actually created or retained. The manifest alone records intended ownership and carries no mutation authority.

The following example produces one exact synthetic manifest before staging the target. Run it from the reviewed checkout in a disposable Linux account. All writes and cleanup are confined to the new scratch directory.

```bash
set -eu
umask 077
scratch=$(mktemp -d /tmp/patteros-owned-proof-XXXXXXXX)
trap 'rm -f -- "$scratch/reviewed/marker" "$scratch/reviewed/manifest.json" "$scratch/target/marker"; rmdir -- "$scratch/reviewed" "$scratch/target" "$scratch"' EXIT
mkdir -- "$scratch/reviewed" "$scratch/target"
printf 'PatterOS synthetic marker\n' > "$scratch/reviewed/marker"
size=$(wc -c < "$scratch/reviewed/marker")
hash=$(sha256sum -- "$scratch/reviewed/marker")
manifest="$scratch/reviewed/manifest.json"
printf '{"files":{"marker":{"bytes":%s,"sha256":"%s"}},"schema":1}\n' "$size" "${hash%% *}" > "$manifest"
pin=df159c1a8c371878e4591526d7e9b4d420e20bd99e19e57859e36995ebe8b131
printf '%s  %s\n' "$pin" "$manifest" | sha256sum --check -
cp -- "$scratch/reviewed/marker" "$scratch/target/marker"
python3 -I -B scripts/owned_file_doctor.py --root "$scratch/target" \
  --manifest "$manifest" --manifest-sha256 "$pin"
```

## Attended native qualification without changing defaults

1. Use an approved disposable stock x86_64 Omarchy account and the exact reviewed checker commit. Run the [base preflight](omarchy-preflight.md) first. Stop on a base hold or unavailable scratch or procfs. Record the selected theme, default browser, browser profile, launcher IDs and shortcuts locally. Record any synthetic provider and model selection. Use the existing session and preserve all those settings.
2. Run the synthetic example. Expect exit 0 and `match` for `marker`. In a repeat of the disposable exercise, vary only scratch evidence. Expect exit 1 for a changed or missing marker, an explicit unowned extra, or an unsafe symlink. Expect exit 2 for a mismatched manifest pin. Confirm the pre-existing synthetic owner file is preserved. Keep the source and pin fixed during target checks.
3. Record the reviewed source and manifest pins, each typed result and whether scratch was removed and the starting selections still agree. Keep raw settings and paths local. This qualifies native manifest comparison in scratch. A real overlay trial still requires a reviewed payload and root mapping, an independently pinned manifest and separate approval for its disposable lifecycle. Menu discovery, browser launch and stock update or rollback have their own observations.
