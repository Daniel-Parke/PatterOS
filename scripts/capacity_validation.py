"""Offline capacity validation helpers; no readiness CLI or runtime probes.

The local-file reader retains the original capacity-only behavior. It is not
a confinement boundary and expects caller-selected input files.
"""

import json
import os
import stat

LIMIT = 65536
LAST_SECOND = 253402300799  # 9999-12-31T23:59:59Z


def number(value, maximum, minimum=0):
    return value if type(value) is int and minimum <= value <= maximum else None


def enum(*items):
    return {"enum": list(items)}


def integer(maximum, minimum=0, nullable=False):
    return {"type": ["integer", "null"] if nullable else "integer", "minimum": minimum, "maximum": maximum}


def closed(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def matches(value, spec, definitions):
    # Only the closed objects, bounded integers and enums declared above are needed here.
    if spec.get("$ref") == "#/$defs/tool":
        spec = definitions["tool"]
    if "enum" in spec:
        return any(type(value) is type(item) and value == item for item in spec["enum"])
    if spec["type"] == "object":
        fields = spec["properties"]
        return isinstance(value, dict) and value.keys() == fields.keys() and all(
            matches(value[key], field, definitions) for key, field in fields.items())
    if value is None:
        return spec["type"] == ["integer", "null"]
    return number(value, spec["maximum"], spec["minimum"]) is not None


def reject_constant(_):
    raise ValueError("Nonstandard JSON number.")


def read_report(path):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("Repeated keys.")
        return fields

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    if path.is_symlink():
        raise ValueError("Input must be a regular local JSON file.")
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            raise ValueError("Input must be a regular local JSON file within the size limit.")
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Input exceeds the size limit.")
    value = json.loads(data, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if not isinstance(value, dict):
        raise ValueError("Input must be a JSON object.")
    return value
