"""Inspect the Omarchy base and desktop helper availability without changing them."""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys


OMARCHY_PIN = "4.6.0-1"
SYSTEM_PATH = "/usr/bin:/bin"
PACKAGE_LINE = re.compile(r"omarchy[ \t]+([0-9]{1,6}(?:\.[0-9]{1,6}){2}-[0-9]{1,6}(?:\.[0-9]{1,6})?)")
HELPERS = {"omarchy": "omarchy", "browser": "xdg-open", "webapp": "omarchy-launch-webapp"}

ADVICE = {
    "unsupported-platform": "Use Linux for Omarchy desktop acceptance.",
    "architecture-unverified": "Check the local architecture before qualifying the desktop base.",
    "unsupported-architecture": "Review the x86_64 Omarchy acceptance target.",
    "ordinary-user-required": "Run the check from the intended ordinary desktop account.",
    "package-query-unavailable": "Check whether the system package database can report the installed Omarchy package.",
    "package-record-unverified": "Review the installed package record locally before qualifying the base.",
    "version-mismatch": "Review the installed release against the pinned package version.",
    "launcher-unverified": "Verify system availability of the Omarchy helper and xdg-open.",
    None: "Check actual menu and browser launch separately in the disposable stock guest.",
}


def desktop_release():
    # The local package query uses the system tool, independent of account PATH.
    try:
        probe = subprocess.run(
            ["/usr/bin/pacman", "-Q", "omarchy"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=3,
            encoding="utf-8", errors="replace", check=False,
            env={"PATH": SYSTEM_PATH, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, "package-query-unavailable"
    if probe.returncode != 0:
        return None, "package-query-unavailable"
    match = PACKAGE_LINE.fullmatch(probe.stdout.removesuffix("\n"))
    if match is None:
        return None, "package-record-unverified"
    version = match[1]
    return version, None if version == OMARCHY_PIN else "version-mismatch"


def inspect():
    machine = platform.machine()
    architecture = "x86_64" if machine == "x86_64" else ("other" if machine else "unknown")
    version, helpers, launcher = None, None, None
    if sys.platform != "linux":
        reason = "unsupported-platform"
    elif architecture == "unknown":
        reason = "architecture-unverified"
    elif architecture != "x86_64":
        reason = "unsupported-architecture"
    elif os.geteuid() == 0:
        reason = "ordinary-user-required"
    else:
        version, reason = desktop_release()
        if reason is None:
            helpers = {key: shutil.which(command, path=SYSTEM_PATH) is not None
                       for key, command in HELPERS.items()}
            if not (helpers["omarchy"] and helpers["browser"]):
                reason = "launcher-unverified"
            else:
                launcher = "webapp-and-browser" if helpers["webapp"] else "browser-only"
    return {
        "schema": 1, "mode": "read-only", "state": "review" if reason else "base-matched",
        "reason": reason, "architecture": architecture, "observed_version": version,
        "pinned_version": OMARCHY_PIN, "helpers": helpers, "launcher": launcher,
        "next": ADVICE[reason],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the versioned redacted report")
    args = parser.parse_args(argv)
    report = inspect()
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(f"Omarchy preflight: {report['state']}.")
        print(f"Installed package: {report['observed_version'] or 'unverified'}. Expected: {OMARCHY_PIN}.")
        if report["launcher"]:
            print(f"Observed system launcher options: {report['launcher']}.")
        if report["reason"]:
            print(f"Reason: {report['reason']}.")
        print(report["next"])
    return int(report["state"] == "review")


if __name__ == "__main__":
    sys.exit(main())
