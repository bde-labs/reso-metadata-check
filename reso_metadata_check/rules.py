"""Fixed values for the check. The reference data is invented and is not the RESO Data Dictionary."""
from typing import Dict, Tuple

MAX_BYTES = 1000000
KINDS = ("integer", "decimal", "string", "timestamp", "date", "boolean", "enum-single", "enum-multi")
KIND_TYPES: Dict[str, Tuple[str, ...]] = {
    "integer": ("Edm.Int16", "Edm.Int32", "Edm.Int64"),
    "decimal": ("Edm.Decimal", "Edm.Double"),
    "string": ("Edm.String",),
    "timestamp": ("Edm.DateTimeOffset",),
    "date": ("Edm.Date",),
    "boolean": ("Edm.Boolean",),
    "enum-single": ("Edm.String",),
    "enum-multi": ("Collection(Edm.String)",),
}
# Kinds whose fields must not declare maxLength, precision or scale.
NO_LENGTH_KINDS = ("integer", "timestamp", "date")
# Signed OData ranges. The retired schema generator used unsigned maximums instead.
INT_RANGES: Dict[str, Tuple[int, int]] = {
    "Edm.Int16": (-32768, 32767),
    "Edm.Int32": (-2147483648, 2147483647),
    "Edm.Int64": (-9223372036854775808, 9223372036854775807),
}
LOOKUP_KEYS = ("lookupKey", "lookupName", "lookupValue", "modificationTimestamp")
NAME_CHARS = "0123456789abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
# Variation rule: names of 3 characters or fewer are skipped, and the edit-distance limit is
# floor(0.25 x raw length) = length // 4. A distance of 1 or less is also called close.
MIN_RAW_LENGTH = 3
MIN_SUBSTRING = 3
CLOSE_DISTANCE = 1
NOTE = "note: a teaching check of invented rules, not RESO certification; a clean result does not mean a feed would pass"


def edit_limit(raw_length: int) -> int:
    return raw_length // 4
