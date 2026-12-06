import sys
from typing import Dict, List, Optional

from .checks import evaluate
from .model import InputError, Metadata, Payload, load_json, parse_metadata, parse_payload
from .rules import MAX_BYTES, NOTE

USAGE = "error: expected --report FILE --reference FILE [--payload FILE]"
OPTIONS = ("--report", "--reference", "--payload")


def read(path: str) -> bytes:
    try:
        if path == "-":
            data: bytes = sys.stdin.buffer.read(MAX_BYTES + 1)
        else:
            with open(path, "rb") as fh:
                data = fh.read(MAX_BYTES + 1)
    except OSError:
        raise InputError("cannot read input")
    return data


def parse_args(argv: List[str]) -> Optional[Dict[str, str]]:
    got: Dict[str, str] = {}
    i = 0
    while i < len(argv):
        if argv[i] not in OPTIONS or argv[i] in got or i + 1 >= len(argv) or argv[i + 1] == "":
            return None
        got[argv[i]] = argv[i + 1]
        i += 2
    if "--report" not in got or "--reference" not in got:
        return None
    return got


def load_all(args: Dict[str, str]) -> List[object]:
    label = ""
    try:
        label = "--report"
        report = parse_metadata(load_json(read(args[label])), False)
        label = "--reference"
        reference = parse_metadata(load_json(read(args[label])), True)
        payload: Optional[Payload] = None
        if "--payload" in args:
            label = "--payload"
            payload = parse_payload(load_json(read(args[label])))
    except InputError as exc:
        raise InputError("%s: %s" % (label, exc))
    return [report, reference, payload]


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    if args is None:
        sys.stderr.write(USAGE + chr(10))
        return 2
    try:
        report, reference, payload = load_all(args)
    except InputError as exc:
        sys.stderr.write("error: %s" % exc + chr(10))
        return 2
    assert isinstance(report, Metadata) and isinstance(reference, Metadata)
    found = evaluate(report, reference, payload if isinstance(payload, Payload) else None)
    errors = sum(1 for item in found if item[0] == "error")
    lines = ["%s: %s: %s: %s" % item for item in found]
    lines.append("errors: %d, warnings: %d" % (errors, len(found) - errors))
    lines.append(NOTE)
    sys.stdout.write("".join(x + chr(10) for x in lines))
    return 1 if errors else 0


def main_cli() -> int:
    """Console-script entry point: run main() on the process arguments."""
    return main(sys.argv[1:])
