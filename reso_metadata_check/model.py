import json
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from .rules import KINDS, LOOKUP_KEYS, MAX_BYTES


class InputError(Exception):
    pass


class Field:
    """One field of the report or the reference. The reference also has a kind and synonyms."""

    def __init__(self, resource: str, name: str, ftype: str) -> None:
        self.resource = resource
        self.name = name
        self.type = ftype
        self.max_length: Optional[int] = None
        self.precision: Optional[int] = None
        self.scale: Optional[int] = None
        self.lookup_name: Optional[str] = None
        self.kind = ""
        self.synonyms: List[str] = []


class Lookup:
    """One lookup row. A value that is not a string is kept as an empty string."""

    def __init__(self, values: Dict[str, str]) -> None:
        self.values = values

    def get(self, key: str) -> str:
        return self.values.get(key, "")


class Metadata:
    def __init__(self, fields: List[Field], lookups: List[Lookup]) -> None:
        self.fields = fields
        self.lookups = lookups


class Payload:
    def __init__(self, resource: str, records: List[Dict[str, Any]]) -> None:
        self.resource = resource
        self.records = records


def unique_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("repeated key")
        out[key] = value
    return out


def refuse_constant(name: str) -> Any:
    raise ValueError("not a JSON value")


def load_json(data: bytes) -> Any:
    if len(data) > MAX_BYTES:
        raise InputError("the file is larger than 1,000,000 bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("the file is not UTF-8")
    if text.strip() == "":
        raise InputError("the file is empty")
    try:
        return json.loads(text, object_pairs_hook=unique_pairs, parse_float=Decimal, parse_constant=refuse_constant)
    except (ValueError, RecursionError):
        raise InputError("the file is not valid JSON with unique keys")


def need_list(top: Any, key: str, required: bool) -> List[Any]:
    if not isinstance(top, dict):
        raise InputError("the top level must be a JSON object")
    if key not in top:
        if required:
            raise InputError("missing key " + key)
        return []
    if not isinstance(top[key], list):
        raise InputError(key + " must be a list")
    return top[key]


def text_of(item: Dict[str, Any], key: str, where: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or value == "":
        raise InputError("%s needs a non-empty string %s" % (where, key))
    return value


def number_of(item: Dict[str, Any], key: str, where: str) -> Optional[int]:
    if key not in item or item[key] is None:
        return None
    value = item[key]
    if type(value) is not int or value < 0:
        raise InputError("%s: %s must be a whole number of 0 or more" % (where, key))
    return value


def parse_fields(items: List[Any], reference: bool) -> List[Field]:
    out: List[Field] = []
    seen = set()
    for i, item in enumerate(items):
        where = "fields[%d]" % i
        if not isinstance(item, dict):
            raise InputError(where + " must be an object")
        field = Field(text_of(item, "resource", where), text_of(item, "field", where), "")
        if reference:
            kind = item.get("kind")
            if kind not in KINDS:
                raise InputError(where + " needs a kind from the list of eight")
            field.kind = str(kind)
            if (field.resource, field.name) in seen:
                raise InputError(where + " repeats an earlier field")
            seen.add((field.resource, field.name))
            synonyms = item.get("synonyms", [])
            if not isinstance(synonyms, list) or not all(isinstance(s, str) for s in synonyms):
                raise InputError(where + ": synonyms must be a list of strings")
            field.synonyms = list(synonyms)
        else:
            field.type = text_of(item, "type", where)
        field.max_length = number_of(item, "maxLength", where)
        field.precision = number_of(item, "precision", where)
        field.scale = number_of(item, "scale", where)
        lookup_name = item.get("lookupName")
        field.lookup_name = lookup_name if isinstance(lookup_name, str) and lookup_name != "" else None
        out.append(field)
    return out


def parse_lookups(items: List[Any]) -> List[Lookup]:
    out: List[Lookup] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError("lookups[%d] must be an object" % i)
        values = {key: item[key] for key in LOOKUP_KEYS if isinstance(item.get(key), str)}
        out.append(Lookup(values))
    return out


def parse_metadata(top: Any, reference: bool) -> Metadata:
    fields = parse_fields(need_list(top, "fields", True), reference)
    lookups = parse_lookups(need_list(top, "lookups", not reference))
    return Metadata(fields, lookups)


def parse_payload(top: Any) -> Payload:
    records = need_list(top, "value", True)
    assert isinstance(top, dict)
    resource = text_of(top, "resource", "the payload")
    out: List[Dict[str, Any]] = []
    for i, record in enumerate(records):
        if not isinstance(record, dict):
            raise InputError("value[%d] must be an object" % i)
        out.append(record)
    return Payload(resource, out)
