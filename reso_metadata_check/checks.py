import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from .model import Field, Metadata, Payload
from .rules import (
    CLOSE_DISTANCE,
    DIGITS,
    INT_RANGES,
    KIND_TYPES,
    LOOKUP_KEYS,
    MIN_RAW_LENGTH,
    MIN_SUBSTRING,
    NAME_CHARS,
    NO_LENGTH_KINDS,
    edit_limit,
)

Finding = Tuple[str, str, str, str]


def show(text: str) -> str:
    """Printable ASCII only, at most 60 characters, so output never carries odd file text."""
    out = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text[:60])
    return out + ("..." if len(text) > 60 else "")


def where_of(field: Field) -> str:
    return show(field.resource) + "." + show(field.name)


def normalize(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch in NAME_CHARS)


def distance(a: str, b: str) -> int:
    """Levenshtein distance."""
    row: List[int] = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        new: List[int] = [i]
        for j, cb in enumerate(b, 1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (0 if ca == cb else 1)))
        row = new
    return row[len(b)]


def variations(name: str, refs: List[str], subject: str) -> List[Tuple[str, str]]:
    """Variation findings (rule, detail) of one local name against reference names."""
    norm = normalize(name)
    exact = [r for r in refs if norm != "" and normalize(r) == norm]
    if exact:
        return [("exact-variation", "%s %s equals reference %s apart from case and punctuation" % (subject, show(name), show(r))) for r in exact]
    if len(name) <= MIN_RAW_LENGTH:
        return []
    out: List[Tuple[str, str]] = []
    for ref in refs:
        other = normalize(ref)
        if norm == "" or other == "":
            continue
        short, long_ = (norm, other) if len(norm) <= len(other) else (other, norm)
        if len(short) > MIN_SUBSTRING and short in long_:
            out.append(("substring-variation", "%s %s contains or is contained in reference %s" % (subject, show(name), show(ref))))
            continue
        dist = distance(norm, other)
        limit = edit_limit(len(name))
        if dist <= limit:
            close = " (close)" if dist <= CLOSE_DISTANCE else ""
            out.append(("edit-variation", "%s %s is within the edit limit %d of reference %s: distance %d%s" % (subject, show(name), limit, show(ref), dist, close)))
    return out


def is_digits(text: str) -> bool:
    return text != "" and all(ch in DIGITS for ch in text)


def valid_date(text: str) -> bool:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    parts = (text[:4], text[5:7], text[8:])
    if not all(is_digits(p) for p in parts):
        return False
    try:
        datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return False
    return True


def valid_clock(text: str) -> bool:
    """hh:mm:ss with an optional fraction of 1 to 9 digits."""
    main, _, fraction = text.partition(".")
    if "." in text and not (is_digits(fraction) and len(fraction) <= 9):
        return False
    if len(main) != 8 or main[2] != ":" or main[5] != ":":
        return False
    hh, mm, ss = main[:2], main[3:5], main[6:]
    if not (is_digits(hh) and is_digits(mm) and is_digits(ss)):
        return False
    return int(hh) <= 23 and int(mm) <= 59 and int(ss) <= 59


def valid_datetime(text: str) -> bool:
    """yyyy-mm-ddThh:mm:ss, an optional fraction, then Z or +hh:mm or -hh:mm."""
    if len(text) < 20 or text[10] != "T" or not valid_date(text[:10]):
        return False
    rest = text[11:]
    if rest.endswith("Z"):
        return valid_clock(rest[:-1])
    if len(rest) < 14 or rest[-6] not in "+-" or rest[-3] != ":":
        return False
    zone_h, zone_m = rest[-5:-3], rest[-2:]
    if not (is_digits(zone_h) and is_digits(zone_m)) or int(zone_h) > 23 or int(zone_m) > 59:
        return False
    return valid_clock(rest[:-6])


def type_kind(report: Metadata, ref: Metadata, found: List[Finding]) -> None:
    ref_by_key = {(f.resource, f.name): f for f in ref.fields}
    for field in report.fields:
        want = ref_by_key.get((field.resource, field.name))
        if want is None:
            for other in ref.fields:
                if other.resource == field.resource and field.name in other.synonyms:
                    found.append(("error", where_of(field), "disallowed-synonym", "the name is a listed synonym of reference field " + show(other.name)))
            continue
        if want.kind in ("enum-single", "enum-multi"):
            continue
        allowed = KIND_TYPES[want.kind]
        if field.type not in allowed:
            found.append(("error", where_of(field), "wrong-type", "kind %s needs type %s" % (want.kind, " or ".join(allowed))))
        if want.kind in NO_LENGTH_KINDS:
            for label, value in (("maxLength", field.max_length), ("precision", field.precision), ("scale", field.scale)):
                if value is not None:
                    found.append(("error", where_of(field), "unexpected-length", "kind %s must not declare %s" % (want.kind, label)))
        if want.kind == "decimal":
            for label, value, suggested in (("precision", field.precision, want.precision), ("scale", field.scale, want.scale)):
                if value is not None and suggested is not None and value != suggested:
                    found.append(("warning", where_of(field), "%s-differs" % label, "declared %d but the reference suggests %d" % (value, suggested)))
        if want.kind == "string" and field.max_length is not None and want.max_length is not None and field.max_length != want.max_length:
            found.append(("warning", where_of(field), "length-differs", "maxLength is %d but the reference suggests %d" % (field.max_length, want.max_length)))


def lookup_link(report: Metadata, ref: Metadata, found: List[Finding]) -> None:
    names: Set[str] = {row.get("lookupName") for row in report.lookups if row.get("lookupName") != ""}
    ref_by_key = {(f.resource, f.name): f for f in ref.fields}
    for field in report.fields:
        want = ref_by_key.get((field.resource, field.name))
        if want is None or want.kind not in ("enum-single", "enum-multi"):
            continue
        allowed = KIND_TYPES[want.kind]
        if field.type not in allowed:
            found.append(("error", where_of(field), "wrong-type", "kind %s needs type %s" % (want.kind, allowed[0])))
        if field.lookup_name is None:
            found.append(("error", where_of(field), "missing-lookup-name", "an enumeration field needs a lookupName"))
        elif field.lookup_name not in names:
            found.append(("error", where_of(field), "unknown-lookup-name", "the lookupName is not in the report lookups"))
    for i, row in enumerate(report.lookups):
        for key in LOOKUP_KEYS:
            if row.get(key) == "":
                found.append(("error", "lookups[%d].%s" % (i, key), "empty-lookup-field", "must be a non-empty string"))


def variation(report: Metadata, ref: Metadata, found: List[Finding]) -> None:
    report_keys = {(f.resource, f.name) for f in report.fields}
    ref_keys = {(f.resource, f.name) for f in ref.fields}
    resources: List[str] = []
    for field in report.fields:
        if field.resource not in resources:
            resources.append(field.resource)
    for resource in resources:
        refs = [f.name for f in ref.fields if f.resource == resource and (resource, f.name) not in report_keys]
        done: Set[str] = set()
        for field in report.fields:
            if field.resource != resource or (resource, field.name) in ref_keys or field.name in done:
                continue
            done.add(field.name)
            for rule, detail in variations(field.name, refs, "field name"):
                found.append(("warning", where_of(field), rule, detail))
    ref_values: Dict[str, List[str]] = {}
    for row in ref.lookups:
        ref_values.setdefault(row.get("lookupName"), []).append(row.get("lookupValue"))
    report_values: Dict[str, Set[str]] = {}
    for row in report.lookups:
        report_values.setdefault(row.get("lookupName"), set()).add(row.get("lookupValue"))
    done_values: Set[Tuple[str, str]] = set()
    for i, row in enumerate(report.lookups):
        lookup_name, value = row.get("lookupName"), row.get("lookupValue")
        if lookup_name == "" or value == "" or lookup_name not in ref_values or value in ref_values[lookup_name] or (lookup_name, value) in done_values:
            continue
        done_values.add((lookup_name, value))
        refs = [v for v in ref_values[lookup_name] if v != "" and v not in report_values[lookup_name]]
        for rule, detail in variations(value, refs, "lookup value"):
            found.append(("warning", "lookups[%d].lookupValue" % i, rule, detail))


def int_problem(ftype: str, value: Any) -> Optional[str]:
    low, high = INT_RANGES[ftype]
    if type(value) is int:
        number = value
    elif ftype == "Edm.Int64" and isinstance(value, str) and len(value) <= 40 and is_digits(value[1:] if value.startswith("-") else value):
        number = int(value)
    else:
        return "must be a JSON integer" + (" or a decimal string" if ftype == "Edm.Int64" else "")
    if number < low or number > high:
        return "is outside the signed %s range %d to %d" % (ftype, low, high)
    return None


def payload_checks(report: Metadata, ref: Metadata, payload: Payload, found: List[Finding]) -> None:
    fields = {f.name: f for f in report.fields if f.resource == payload.resource}
    ref_by_key = {(f.resource, f.name): f for f in ref.fields}
    values: Dict[str, Set[str]] = {}
    for row in report.lookups:
        values.setdefault(row.get("lookupName"), set()).add(row.get("lookupValue"))
    for r, record in enumerate(payload.records):
        for name, value in record.items():
            where = show(payload.resource) + "." + show(name)
            field = fields.get(name)
            if field is None:
                found.append(("error", where, "unadvertised-field", "record %d: the field is not in the report" % r))
                continue
            if value is None:
                continue
            problem: Optional[str] = None
            if field.type in INT_RANGES:
                text = int_problem(field.type, value)
                if text is not None:
                    found.append(("error", where, "int-range", "record %d: value %s" % (r, text)))
            elif field.type == "Edm.String" and isinstance(value, str) and field.max_length is not None and len(value) > field.max_length:
                found.append(("warning", where, "string-length", "record %d: the value is longer than maxLength %d" % (r, field.max_length)))
            elif field.type == "Edm.DateTimeOffset" and not (isinstance(value, str) and valid_datetime(value)):
                found.append(("error", where, "datetime-format", "record %d: needs ISO 8601 with a time zone, Z or +hh:mm" % r))
            elif field.type == "Edm.Date" and not (isinstance(value, str) and valid_date(value)):
                found.append(("error", where, "date-format", "record %d: needs yyyy-mm-dd with no time part" % r))
            want = ref_by_key.get((payload.resource, name))
            if want is None or want.kind not in ("enum-single", "enum-multi") or field.lookup_name not in values:
                continue
            allowed = values[str(field.lookup_name)]
            if want.kind == "enum-single":
                items: List[Any] = [value]
                problem = None if isinstance(value, str) else "needs a string"
            else:
                items = value if isinstance(value, list) else []
                problem = None if isinstance(value, list) else "needs a JSON array"
            if problem is not None:
                found.append(("error", where, "unadvertised-enum", "record %d: %s" % (r, problem)))
                continue
            for k, item in enumerate(items):
                if not isinstance(item, str) or item not in allowed:
                    found.append(("error", where, "unadvertised-enum", "record %d item %d: not a lookupValue of the field's lookupName" % (r, k)))


def evaluate(report: Metadata, ref: Metadata, payload: Optional[Payload]) -> List[Finding]:
    found: List[Finding] = []
    type_kind(report, ref, found)
    lookup_link(report, ref, found)
    variation(report, ref, found)
    if payload is not None:
        payload_checks(report, ref, payload, found)
    return found
