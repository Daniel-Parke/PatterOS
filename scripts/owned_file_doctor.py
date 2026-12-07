"""Compare explicitly owned files with an independently reviewed local manifest."""
import argparse
from contextlib import contextmanager
import errno
from hashlib import sha256
import hmac
import json
import os
import re
import stat
import sys


MAX_MANIFEST_BYTES = 64 * 1024
MAX_FILES = 128
MAX_BYTES = 16 * 1024 * 1024
MAX_COMPONENTS = 16
HASH = re.compile(r"[0-9a-f]{64}")
COMPONENT = re.compile(r"[A-Za-z0-9._-]{1,128}")


class Review(ValueError):
    """A fixed diagnostic reason that can be reported without leaking inputs."""


def parts(path, absolute=False):
    if not isinstance(path, str) or len(path) > 4096 or path.startswith("/") != absolute:
        raise Review("invalid-path")
    components = path[1:].split("/") if absolute else path.split("/")
    if (len(components) > MAX_COMPONENTS or any(
            name in ("", ".", "..") or not COMPONENT.fullmatch(name) for name in components)):
        raise Review("invalid-path")
    return components


def mount_id(fd):
    # A bind mount can share st_dev with the selected root.
    try:
        with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as info:
            for line in info:
                key, _, value = line.partition(":")
                if key == "mnt_id" and value.strip().isdigit():
                    return int(value)
    except (OSError, UnicodeError):
        pass
    raise Review("mount-unverified")


@contextmanager
def descriptor(path, flags, parent=None):
    fd = os.open(path, flags, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def directory(start, components, mount=None):
    fd = os.dup(start)
    try:
        for name in components:
            child = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            if mount is not None and mount_id(fd) != mount:
                raise Review("unsafe")
        yield fd
    finally:
        os.close(fd)


def snapshot(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_regular(parent, name, limit, *, size=None, mount=None):
    # Inspect the leaf without opening a FIFO, device or symlink for reading.
    with descriptor(name, os.O_PATH | os.O_NOFOLLOW, parent) as target:
        before = os.fstat(target)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise Review("unsafe")
        if mount is not None and mount_id(target) != mount:
            raise Review("unsafe")
        if size is not None and before.st_size != size:
            raise Review("changed")
        if before.st_size > limit:
            raise Review("limit-exceeded")
        pinned = snapshot(before)
        try:
            with open(f"/proc/self/fd/{target}", "rb") as stream:
                if snapshot(os.fstat(stream.fileno())) != pinned:
                    raise Review("unstable")
                body = stream.read(limit + 1)
                if len(body) != before.st_size or snapshot(os.fstat(stream.fileno())) != pinned:
                    raise Review("unstable")
        except OSError:
            raise Review("descriptor-unverified") from None
        try:
            current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            raise Review("unstable") from None
        if snapshot(current) != pinned:
            raise Review("unstable")
    return body


def unique_fields(items):
    result = {}
    for key, value in items:
        if key in result:
            raise Review("duplicate-field")
        result[key] = value
    return result


def manifest_integer(token):
    if len(token) > len(str(MAX_BYTES)):
        raise Review("invalid-manifest")
    return int(token)


def read_manifest(system, path, expected):
    if not HASH.fullmatch(expected):
        raise Review("invalid-manifest-pin")
    components = parts(path, absolute=True)
    with directory(system, components[:-1]) as parent:
        body = read_regular(parent, components[-1], MAX_MANIFEST_BYTES)
    if not hmac.compare_digest(sha256(body).hexdigest(), expected):
        raise Review("manifest-pin-mismatch")
    try:
        record = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields, parse_int=manifest_integer)
    except Review:
        raise
    except (ValueError, RecursionError):
        raise Review("invalid-manifest") from None
    if (not isinstance(record, dict) or record.keys() != {"schema", "files"}
            or type(record["schema"]) is not int or record["schema"] != 1):
        raise Review("invalid-manifest")
    files = record["files"]
    if not isinstance(files, dict) or not 0 < len(files) <= MAX_FILES:
        raise Review("invalid-manifest")
    total = 0
    for path, pin in files.items():
        components = parts(path)
        if any("/".join(components[:index]) in files for index in range(1, len(components))):
            raise Review("conflicting-manifest-paths")
        if (not isinstance(pin, dict) or pin.keys() != {"bytes", "sha256"}
                or type(pin["bytes"]) is not int or not 0 <= pin["bytes"] <= MAX_BYTES
                or not isinstance(pin["sha256"], str) or not HASH.fullmatch(pin["sha256"])):
            raise Review("invalid-manifest")
        total += pin["bytes"]
    if total > MAX_BYTES:
        raise Review("limit-exceeded")
    return files


def file_state(root, mount, path, pin):
    components = parts(path)
    try:
        with directory(root, components[:-1], mount) as parent:
            body = read_regular(parent, components[-1], pin["bytes"], size=pin["bytes"], mount=mount)
    except FileNotFoundError:
        return "missing"
    except Review as exc:
        return str(exc) if str(exc) in {"changed", "unsafe", "unstable"} else "unverified"
    except OSError as exc:
        return "unsafe" if exc.errno in (errno.ELOOP, errno.ENOTDIR) else "unverified"
    return "match" if hmac.compare_digest(sha256(body).hexdigest(), pin["sha256"]) else "changed"


def report(state, reason=None, files=None):
    return {"schema": 1, "mode": "read-only", "authority": "none",
            "state": state, "reason": reason, "files": [] if files is None else files}


def inspect(root, manifest, pin, requested):
    if sys.platform != "linux" or not hasattr(os, "O_PATH"):
        return report("invalid", "linux-required")
    try:
        components = parts(root, absolute=True)
        if len(requested) > MAX_FILES or len(set(requested)) != len(requested):
            raise Review("invalid-selection")
        for path in requested:
            parts(path)
        with descriptor("/", os.O_PATH | os.O_DIRECTORY) as system:
            files = read_manifest(system, manifest, pin)
            selected = sorted(requested or files)
            states = {path: "unverified" if path in files else "unowned" for path in selected}
            reason = None
            if any(path in files for path in selected):
                try:
                    with directory(system, components) as target:
                        mount = mount_id(target)
                        for path in selected:
                            if path in files:
                                states[path] = file_state(target, mount, path, files[path])
                except (OSError, Review):
                    reason = "root-unverified"
    except Review as exc:
        return report("invalid", str(exc))
    except OSError:
        return report("invalid", "manifest-unreadable")
    rows = [{"path": path, "state": state} for path, state in states.items()]
    return report("match" if all(state == "match" for state in states.values()) else "review",
                  reason, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Absolute path of the reviewed local directory")
    parser.add_argument("--manifest", required=True, help="Absolute path of the reviewed file manifest")
    parser.add_argument("--manifest-sha256", required=True, help="Independently supplied manifest digest")
    parser.add_argument("--path", action="append", default=[], help="Check one relative path; repeat for a subset")
    args = parser.parse_args()
    output = inspect(args.root, args.manifest, args.manifest_sha256, args.path)
    print(json.dumps(output, sort_keys=True))
    return {"match": 0, "review": 1, "invalid": 2}[output["state"]]


if __name__ == "__main__":
    sys.exit(main())
