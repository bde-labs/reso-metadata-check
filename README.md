# reso-metadata-check

Check an invented RESO-style MLS metadata report and listing payload against a reference and flag wrong types, missing lookups, name variations and bad values.

[![Checks](https://github.com/bde-labs/reso-metadata-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/reso-metadata-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/reso-metadata-check reso-metadata-check --report report.json --reference reference.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/reso-metadata-check
reso-metadata-check --report report.json --reference reference.json

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/reso-metadata-check.git && cd reso-metadata-check
python3 -B -m reso_metadata_check --report samples/report_bad.json --reference samples/reference.json --payload samples/payload_bad.json
python3 -B -m reso_metadata_check --report samples/report_clean.json --reference samples/reference.json --payload samples/payload_good.json
bash check
```

Output of `python3 -B -m reso_metadata_check --report samples/report_bad.json --reference samples/reference.json --payload samples/payload_bad.json` (exit code 1):

```text
error: Dwelling.RoomCount: wrong-type: kind integer needs type Edm.Int16 or Edm.Int32 or Edm.Int64
error: Dwelling.RoomCount: unexpected-length: kind integer must not declare maxLength
warning: Dwelling.AskingAmount: precision-differs: declared 10 but the reference suggests 14
warning: Dwelling.Summary: length-differs: maxLength is 100 but the reference suggests 255
error: Dwelling.ListedAt: unexpected-length: kind timestamp must not declare precision
error: Dwelling.HasPool: wrong-type: kind boolean needs type Edm.Boolean
error: Dwelling.NumRooms: disallowed-synonym: the name is a listed synonym of reference field RoomCount
error: Dwelling.SaleState: missing-lookup-name: an enumeration field needs a lookupName
error: Dwelling.Features: wrong-type: kind enum-multi needs type Collection(Edm.String)
error: Dwelling.Features: unknown-lookup-name: the lookupName is not in the report lookups
error: lookups[8].lookupValue: empty-lookup-field: must be a non-empty string
error: lookups[9].modificationTimestamp: empty-lookup-field: must be a non-empty string
warning: Dwelling.Built_On: exact-variation: field name Built_On equals reference BuiltOn apart from case and punctuation
warning: lookups[1].lookupValue: edit-variation: lookup value Cancelled is within the edit limit 2 of reference Canceled: distance 1 (close)
warning: lookups[2].lookupValue: edit-variation: lookup value Hold is within the edit limit 1 of reference Held: distance 1 (close)
warning: lookups[5].lookupValue: substring-variation: lookup value Carport-One Car contains or is contained in reference Carport
warning: lookups[6].lookupValue: exact-variation: lookup value Built In Gas Oven equals reference Built-in Gas Oven apart from case and punctuation
error: Dwelling.ListedAt: datetime-format: record 0: needs ISO 8601 with a time zone, Z or +hh:mm
error: Dwelling.BuiltOn: unadvertised-field: record 0: the field is not in the report
error: Dwelling.Colour: unadvertised-field: record 0: the field is not in the report
error: Dwelling.ListedAt: datetime-format: record 1: needs ISO 8601 with a time zone, Z or +hh:mm
error: Dwelling.BuiltOn: unadvertised-field: record 1: the field is not in the report
errors: 15, warnings: 7
note: a teaching check of invented rules, not RESO certification; a clean result does not mean a feed would pass
```

A teaching check of invented RESO-style MLS metadata and listing payloads against public rules. It is not RESO certification, and passing it does not mean a feed would pass.

This is an offline checker for people who work with MLS listing data. You give it an invented metadata report (a JSON list of fields with OData types and a list of lookups), an invented reference (the same shape plus a `kind` for each field) and, optionally, a few invented listing records. It prints each problem with the field name and the rule. It never downloads anything, writes no file and uses only the standard library.

The reference is invented, written from the plain rules. It is not the RESO Data Dictionary; no RESO file, sheet row, lookup list or code is copied, and the RESO EULA was not reviewed in full. This is a teaching check of public rules, not RESO certification. The sample data is made up: invented resource, field and lookup names and invented values, no real listing, address, agent or MLS data.

## Use

    python3 -B -m reso_metadata_check --report REPORT.json --reference REFERENCE.json [--payload PAYLOAD.json]
    bash check

Each file argument is a path, or `-` for standard input (for one file only). Files are UTF-8 JSON of at most 1,000,000 bytes.

- Report: `{"fields": [{"resource", "field", "type", "maxLength", "precision", "scale", "lookupName"}], "lookups": [{"lookupKey", "lookupName", "lookupValue", "standardLookupValue", "legacyODataValue", "modificationTimestamp"}]}`. `resource`, `field` and `type` are required text; the others are optional. `type` is an OData string such as `Edm.Int32` or `Collection(Edm.String)`.
- Reference: `{"fields": [{"resource", "field", "kind", "synonyms", "maxLength", "precision", "scale"}], "lookups": [{"lookupName", "lookupValue"}]}`. `kind` is one of `integer`, `decimal`, `string`, `timestamp`, `date`, `boolean`, `enum-single`, `enum-multi`; `synonyms` is optional; `lookups` is optional here and required in the report.
- Payload: `{"resource": "...", "value": [records]}`.

Output is one line per finding, `SEVERITY: RESOURCE.FIELD: RULE: DETAIL` (`error` or `warning`; lookup rows use `lookups[N].KEY`), then `errors: E, warnings: W` and a fixed note line. Exit 1 if there is any error, 0 otherwise (warnings alone exit 0), 2 for a usage problem or an input that cannot be used (unreadable, empty, over 1,000,000 bytes, not UTF-8 or JSON, repeated key, NaN, missing or wrong-shaped key, unknown reference `kind`, repeated reference field): one stderr line `error: --report: <reason>` (or `--reference`, `--payload`) and nothing on stdout. Names in output are cut to 60 characters and non-ASCII is shown as `?`.

## Rules

- Type and kind: a report field that is in the reference (same resource and name) must have the type of its kind: `integer` Int16, Int32 or Int64; `decimal` Decimal or Double; `string` String; `timestamp` DateTimeOffset; `date` Date; `boolean` Boolean (`wrong-type`, error). `integer`, `timestamp` and `date` fields must not declare `maxLength`, `precision` or `scale` (`unexpected-length`, error). A differing `decimal` precision or scale, or `string` maxLength, is a warning (`precision-differs`, `scale-differs`, `length-differs`). A field not in the reference whose name is a `synonyms` entry of a reference field in the same resource is `disallowed-synonym` (error).
- Lookup link: `enum-single` must be `Edm.String`, `enum-multi` must be `Collection(Edm.String)` (`wrong-type`), and each needs a `lookupName` that is in the report lookups (`missing-lookup-name`, `unknown-lookup-name`). A lookup row needs non-empty `lookupKey`, `lookupName`, `lookupValue` and `modificationTimestamp` (`empty-lookup-field`); the other two keys may be empty.
- Variation (warnings): a local field name (per resource) or lookup value (per `lookupName`) that is not in the reference is compared with each reference name of the same level that the report does not also contain. Names are lower-cased and stripped to `0-9a-z`. Equal normalized names with different raw names are an `exact-variation` at any length, and then only exact matches are reported. Otherwise raw names of 3 characters or fewer are skipped, a normalized name longer than 3 inside the other is a `substring-variation`, and a Levenshtein distance of at most `floor(0.25 x raw length of the local name)` is an `edit-variation` (a distance of 1 or less adds `(close)`).
- Payload: a key that is not a report field of the payload resource is `unadvertised-field` (error); null is skipped. Integer types need JSON integers in the signed range, `Edm.Int64` also a decimal string (`int-range`). An `Edm.String` longer than `maxLength` is a `string-length` warning. `Edm.DateTimeOffset` needs ISO 8601 with `Z` or `+hh:mm`, `Edm.Date` needs `yyyy-mm-dd` (`datetime-format`, `date-format`). An enum value that is not a `lookupValue` of the field's `lookupName` is `unadvertised-enum` (`enum-multi` is a JSON array checked item by item). Records are numbered from 0. Other value types are not checked.

## The edit-distance gap, pinned in the tests

RCP 40 says: "terms of length 5-8 characters will allow up to 1 edit distance variation, and 9-12 will allow 2". The retired and current certification code does something different: it allows `floor(0.25 x length)` edits, with names lower-cased and stripped to `0-9a-z`, a minimum matching length of 3 and a close-match distance of 1. The limits differ at length 4 (code 1, text none), at length 8 (code 2, text 1) and at length 12 (code 3, text 2). This tool follows the code. The test `test_variation_pinned_rows` pins the six rows of the Goal, including a length 8 name at distance 2 (reported) and a length 7 name at distance 2 (not reported).

The retired schema generator allowed unsigned maximums (`2**16 - 1` and so on); OData integers are signed, so 32768 is rejected for `Edm.Int16`.

## Open facts and out of scope

Open: whether DD 2.1 keeps the DD 2.0 list of ignored enumerations; whether the hosted variations service uses the same threshold as the code; whether a too-long string is a warning or a certification failure (the RCP text says failure, the code treats it as a warning in one path, so `string-length` is a warning here); the DD 2.1 reference contents and the `IsFlags` simple-identifier rule are not modeled. Out of scope: fetching metadata from any server, the OData XML metadata format, resource expansions and complex types, certification scoring, replication paging.


## Contributing

Bug reports and rule corrections are welcome. Open an issue at https://github.com/bde-labs/reso-metadata-check/issues, or start a
thread at https://github.com/bde-labs/reso-metadata-check/discussions. Run `bash check` before you send a change; it must exit 0.
