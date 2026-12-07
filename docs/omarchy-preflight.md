# Check the Omarchy base offline

Run the standalone preflight from a reviewed checkout with Python 3.11 or newer, under the ordinary account intended for desktop testing.

```bash
python3 -I -B scripts/omarchy_preflight.py
python3 -I -B scripts/omarchy_preflight.py --json
```

The check uses the local package database to compare the installed `omarchy` package with the x86_64 acceptance pin `4.6.0-1`. It looks for executable system helpers without launching them. The system browser fallback uses `xdg-open`. The optional `omarchy-launch-webapp` adds a candidate frameless path. The report excludes account paths, environment values, raw command output and credentials.

| Result | Next action |
| --- | --- |
| `base-matched` (exit 0) | Review stock app-menu and browser launch in a disposable guest. The observed version and helper presence satisfy only this check. |
| `review` (exit 1) | Follow the typed reason for unsupported context, package query or version, or missing system launcher support. Missing or unreadable evidence stays unverified. |

The JSON contract has `schema: 1` and `mode: read-only`. `observed_version` is non-null only for a recognized stable package-version format. `helpers` is null before the exact base matches. Executable presence supplies no evidence about package authenticity, command integrity, the effective graphical environment or successful app launch. This check creates no state and performs no update, install, service action or network request.

Owned overlay drift and repair, CPU and GPU readiness, and native menu or update acceptance have their own prerequisites. Use the [offline recovery handoff](recovery-handoff.md) for supplied boot and service evidence.

See the [Arch package query manual](https://man.archlinux.org/man/pacman.8.en) and [upstream Omarchy 4.6.0 release](https://github.com/omacom/omarchy/releases/tag/v4.6.0).
