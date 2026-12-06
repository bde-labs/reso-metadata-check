import contextlib
import io
import json
import os
import sys
import unittest
from typing import Any, Dict, List, Optional, Tuple

from reso_metadata_check.checks import distance, evaluate, normalize, valid_date, valid_datetime, variations
from reso_metadata_check.cli import main
from reso_metadata_check.model import InputError, load_json, parse_metadata, parse_payload
from reso_metadata_check.rules import NOTE, edit_limit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Doc = Dict[str, Any]
R = "Dwelling"


def fld(name: str, ftype: str, **more: Any) -> Doc:
    doc: Doc = {"resource": R, "field": name, "type": ftype}
    doc.update(more)
    return doc


def rf(name: str, kind: str, **more: Any) -> Doc:
    doc: Doc = {"resource": R, "field": name, "kind": kind}
    doc.update(more)
    return doc


def row(key: str, name: str, value: str) -> Doc:
    return {"lookupKey": key, "lookupName": name, "lookupValue": value, "modificationTimestamp": "2026-01-05T10:00:00Z"}


def ref_lookups(name: str, values: List[str]) -> List[Doc]:
    return [{"lookupName": name, "lookupValue": v} for v in values]


def check(report: Doc, ref: Doc, payload: Optional[Doc] = None) -> List[Tuple[str, str, str]]:
    found = evaluate(parse_metadata(report, False), parse_metadata(ref, True), parse_payload(payload) if payload is not None else None)
    return [(severity, where, rule) for severity, where, rule, _ in found]


def one_field(ftype: str, kind: str, **more: Any) -> List[Tuple[str, str, str]]:
    return check({"fields": [fld("F", ftype, **more)], "lookups": []}, {"fields": [rf("F", kind)]})


def run(args: List[str], stdin: Optional[bytes] = None) -> List[object]:
    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdin
    if stdin is not None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(stdin), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args)
    finally:
        sys.stdin = saved
    return [code, out.getvalue(), err.getvalue()]


def sample(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def pair(report: str, reference: str = "reference.json") -> List[str]:
    return ["--report", sample(report), "--reference", sample(reference)]


def payload_findings(ftype: str, value: Any, kind: str = "integer", **more: Any) -> List[Tuple[str, str, str]]:
    report: Doc = {"fields": [fld("F", ftype, **more)], "lookups": []}
    return check(report, {"fields": [rf("F", kind)]}, {"resource": R, "value": [{"F": value}]})


class ResoMetadataCheckTest(unittest.TestCase):
    def test_type_kind_rules(self) -> None:
        self.assertEqual(one_field("Edm.Int64", "integer"), [])
        self.assertEqual(
            one_field("Edm.Int32", "integer", maxLength=5, precision=2, scale=0),
            [("error", "Dwelling.F", "unexpected-length")] * 3,
        )
        self.assertEqual(one_field("Edm.String", "decimal"), [("error", "Dwelling.F", "wrong-type")])
        self.assertEqual(one_field("Edm.DateTimeOffset", "timestamp", scale=1), [("error", "Dwelling.F", "unexpected-length")])
        self.assertEqual(one_field("Edm.Date", "date", maxLength=10), [("error", "Dwelling.F", "unexpected-length")])
        self.assertEqual(one_field("Edm.String", "boolean"), [("error", "Dwelling.F", "wrong-type")])
        decimal_ref: Doc = {"fields": [rf("F", "decimal", precision=14, scale=2)]}
        same: Doc = {"fields": [fld("F", "Edm.Decimal", precision=14, scale=2)], "lookups": []}
        self.assertEqual(check(same, decimal_ref), [])
        other: Doc = {"fields": [fld("F", "Edm.Decimal", precision=10, scale=3)], "lookups": []}
        self.assertEqual(check(other, decimal_ref), [("warning", "Dwelling.F", "precision-differs"), ("warning", "Dwelling.F", "scale-differs")])
        string_ref: Doc = {"fields": [rf("F", "string", maxLength=255)]}
        self.assertEqual(check({"fields": [fld("F", "Edm.String", maxLength=255)], "lookups": []}, string_ref), [])
        self.assertEqual(check({"fields": [fld("F", "Edm.String", maxLength=100)], "lookups": []}, string_ref), [("warning", "Dwelling.F", "length-differs")])
        self.assertEqual(check({"fields": [fld("Local", "Edm.Int32", maxLength=3)], "lookups": []}, string_ref), [])

    def test_disallowed_synonym(self) -> None:
        ref: Doc = {"fields": [rf("RoomCount", "integer", synonyms=["NumRooms"])]}
        both: Doc = {"fields": [fld("RoomCount", "Edm.Int32"), fld("NumRooms", "Edm.Int32")], "lookups": []}
        self.assertEqual(check(both, ref), [("error", "Dwelling.NumRooms", "disallowed-synonym")])
        only_synonym: Doc = {"fields": [fld("NumRooms", "Edm.Int32")], "lookups": []}
        self.assertEqual(check(only_synonym, ref), [("error", "Dwelling.NumRooms", "disallowed-synonym")])

    def test_lookup_link(self) -> None:
        ref: Doc = {"fields": [rf("One", "enum-single"), rf("Many", "enum-multi")]}
        rows = [row("k1", "Names", "A"), row("k2", "Names", "B")]
        good: Doc = {"fields": [fld("One", "Edm.String", lookupName="Names"), fld("Many", "Collection(Edm.String)", lookupName="Names")], "lookups": rows}
        self.assertEqual(check(good, ref), [])
        bad: Doc = {"fields": [fld("One", "Collection(Edm.String)"), fld("Many", "Edm.String", lookupName="Other")], "lookups": rows}
        self.assertEqual(
            check(bad, ref),
            [
                ("error", "Dwelling.One", "wrong-type"),
                ("error", "Dwelling.One", "missing-lookup-name"),
                ("error", "Dwelling.Many", "wrong-type"),
                ("error", "Dwelling.Many", "unknown-lookup-name"),
            ],
        )
        empty_rows: List[Doc] = [{"lookupKey": "", "lookupName": "Names", "lookupValue": "A", "modificationTimestamp": "x"}]
        empty_rows.append({"lookupKey": "k", "lookupName": "Names", "lookupValue": "B", "modificationTimestamp": "x", "standardLookupValue": "", "legacyODataValue": ""})
        empty_rows.append({"lookupKey": "k", "lookupName": "Names", "lookupValue": 5})
        self.assertEqual(
            check({"fields": [], "lookups": empty_rows}, ref),
            [
                ("error", "lookups[0].lookupKey", "empty-lookup-field"),
                ("error", "lookups[2].lookupValue", "empty-lookup-field"),
                ("error", "lookups[2].modificationTimestamp", "empty-lookup-field"),
            ],
        )

    def test_variation_pinned_rows(self) -> None:
        rows = [
            ("Cancelled", "Canceled", "edit-variation", 1, 2),
            ("Built In Gas Oven", "Built-in Gas Oven", "exact-variation", 0, 4),
            ("Carport-One Car", "Carport", "substring-variation", 0, 0),
            ("Hold", "Held", "edit-variation", 1, 1),
            ("Pantries", "Pantrial", "edit-variation", 2, 2),
        ]
        for local, reference, rule, dist, limit in rows:
            with self.subTest(local=local):
                found = variations(local, [reference], "lookup value")
                self.assertEqual([item[0] for item in found], [rule])
                if rule == "edit-variation":
                    self.assertEqual(distance(normalize(local), normalize(reference)), dist)
                    self.assertEqual(edit_limit(len(local)), limit)
                    self.assertEqual(found[0][1].endswith("(close)"), dist <= 1)
        self.assertEqual(variations("Gas Stove", ["Gas Range"], "lookup value"), [])
        self.assertEqual(distance("gasstove", "gasrange"), 4)
        self.assertEqual(variations("Pantrie", ["Pantrai"], "lookup value"), [])
        self.assertEqual([edit_limit(n) for n in range(4, 14)], [1, 1, 1, 1, 2, 2, 2, 2, 3, 3])

    def test_variation_rules(self) -> None:
        self.assertEqual(normalize("Built-in Gas_Oven 2"), "builtingasoven2")
        self.assertEqual([r for r, _ in variations("AB", ["ab"], "field name")], ["exact-variation"])
        self.assertEqual([r for r, _ in variations("Cancelled", ["Canceled", "Held"], "x")], ["edit-variation"])
        self.assertEqual([r for r, _ in variations("Gas Range", ["gas range", "Gas Rang"], "x")], ["exact-variation"])
        self.assertEqual([r for r, _ in variations("Porch1", ["Porch", "Porches"], "x")], ["substring-variation"])
        ref: Doc = {"fields": [rf("BuiltOn", "date"), rf("ListedAt", "timestamp")], "lookups": ref_lookups("Names", ["Canceled", "Held"])}
        report: Doc = {
            "fields": [fld("BuiltOn", "Edm.Date"), fld("Built_On", "Edm.Date"), fld("ListedAT", "Edm.DateTimeOffset")],
            "lookups": [row("k1", "Names", "Held"), row("k2", "Names", "Cancelled"), row("k3", "Elsewhere", "Cancelled")],
        }
        self.assertEqual(check(report, ref), [("warning", "Dwelling.ListedAT", "exact-variation"), ("warning", "lookups[1].lookupValue", "edit-variation")])
        shared: Doc = {"fields": [fld("Built_On", "Edm.Date"), fld("BuiltOn", "Edm.Date")], "lookups": []}
        self.assertEqual(check(shared, ref), [])

    def test_payload_integers(self) -> None:
        ok: List[Tuple[str, str, str]] = []
        self.assertEqual(payload_findings("Edm.Int16", 32767), ok)
        self.assertEqual(payload_findings("Edm.Int16", 32768), [("error", "Dwelling.F", "int-range")])
        self.assertEqual(payload_findings("Edm.Int16", -32769), [("error", "Dwelling.F", "int-range")])
        self.assertEqual(payload_findings("Edm.Int32", 2147483647), ok)
        self.assertEqual(payload_findings("Edm.Int64", 9223372036854775807), ok)
        self.assertEqual(payload_findings("Edm.Int64", "9223372036854775807"), ok)
        self.assertEqual(payload_findings("Edm.Int64", "9223372036854775808"), [("error", "Dwelling.F", "int-range")])
        self.assertEqual(payload_findings("Edm.Int64", 18446744073709551615), [("error", "Dwelling.F", "int-range")])
        for bad in ("12", 1.5, True, [1], "1e3"):
            with self.subTest(value=bad):
                self.assertEqual(payload_findings("Edm.Int32", bad), [("error", "Dwelling.F", "int-range")])
        self.assertEqual(payload_findings("Edm.Int32", None), ok)

    def test_payload_text_dates_and_enums(self) -> None:
        self.assertEqual(payload_findings("Edm.String", "abcd", "string", maxLength=4), [])
        self.assertEqual(payload_findings("Edm.String", "abcde", "string", maxLength=4), [("warning", "Dwelling.F", "string-length")])
        for good in ("2026-03-04T09:30:00Z", "2026-03-04T09:30:00.123456789+05:30", "2026-03-04T23:59:59-06:00"):
            self.assertTrue(valid_datetime(good), good)
        for bad in ("2026-03-04", "2026-03-04 09:30:00Z", "2026-03-04T09:30:00", "2026-03-04T24:00:00Z", "2026-03-04T09:30:00+0530", "2026-13-04T09:30:00Z"):
            self.assertFalse(valid_datetime(bad), bad)
        self.assertTrue(valid_date("2000-02-29"))
        for bad in ("2026-02-29", "2026-2-09", "2026-03-04T00:00:00Z", "0000-01-01"):
            self.assertFalse(valid_date(bad), bad)
        self.assertEqual(payload_findings("Edm.DateTimeOffset", "2026-03-04T09:30:00Z", "timestamp"), [])
        self.assertEqual(payload_findings("Edm.DateTimeOffset", "2026-03-04", "timestamp"), [("error", "Dwelling.F", "datetime-format")])
        self.assertEqual(payload_findings("Edm.Date", "2026-03-04", "date"), [])
        self.assertEqual(payload_findings("Edm.Date", "2026-03-04T00:00:00Z", "date"), [("error", "Dwelling.F", "date-format")])
        rows = [row("k1", "Names", "A"), row("k2", "Names", "B")]
        single: Doc = {"fields": [fld("F", "Edm.String", lookupName="Names")], "lookups": rows}
        multi: Doc = {"fields": [fld("F", "Collection(Edm.String)", lookupName="Names")], "lookups": rows}
        records: List[Any] = [{"F": "A"}, {"F": "C"}, {"F": 5}, {"G": 1}]
        self.assertEqual(
            check(single, {"fields": [rf("F", "enum-single")]}, {"resource": R, "value": records}),
            [("error", "Dwelling.F", "unadvertised-enum"), ("error", "Dwelling.F", "unadvertised-enum"), ("error", "Dwelling.G", "unadvertised-field")],
        )
        records = [{"F": ["A", "B"]}, {"F": ["A", "Z", 3]}, {"F": "A"}, {"F": []}]
        self.assertEqual(
            check(multi, {"fields": [rf("F", "enum-multi")]}, {"resource": R, "value": records}),
            [("error", "Dwelling.F", "unadvertised-enum")] * 3,
        )
        other: Doc = {"resource": "Annex", "value": [{"F": "A"}]}
        self.assertEqual(check(single, {"fields": [rf("F", "enum-single")]}, other), [("error", "Annex.F", "unadvertised-field")])

    def test_input_errors_exit_two(self) -> None:
        def reason(top: Any, reference: bool = False) -> str:
            try:
                parse_metadata(top, reference)
            except InputError as exc:
                return str(exc)
            return ""

        self.assertEqual(reason([]), "the top level must be a JSON object")
        self.assertEqual(reason({}), "missing key fields")
        self.assertEqual(reason({"fields": []}), "missing key lookups")
        self.assertEqual(reason({"fields": []}, True), "")
        self.assertEqual(reason({"fields": [5], "lookups": []}), "fields[0] must be an object")
        self.assertEqual(reason({"fields": [{"resource": "R", "field": "F"}], "lookups": []}), "fields[0] needs a non-empty string type")
        self.assertEqual(reason({"fields": [fld("F", "Edm.String", maxLength=-1)], "lookups": []}), "fields[0]: maxLength must be a whole number of 0 or more")
        self.assertEqual(reason({"fields": [rf("F", "number")]}, True), "fields[0] needs a kind from the list of eight")
        self.assertEqual(reason({"fields": [rf("F", "date"), rf("F", "date")]}, True), "fields[1] repeats an earlier field")
        self.assertEqual(reason({"fields": [rf("F", "date", synonyms="x")]}, True), "fields[0]: synonyms must be a list of strings")
        self.assertEqual(reason({"fields": [], "lookups": [3]}), "lookups[0] must be an object")
        for data, text in ((b"", "the file is empty"), (bytes([255]), "the file is not UTF-8"), (b"{", "the file is not valid JSON with unique keys"), (b'{"a": 1, "a": 2}', "the file is not valid JSON with unique keys"), (b"NaN", "the file is not valid JSON with unique keys"), (b" " * 1000001, "the file is larger than 1,000,000 bytes")):
            with self.subTest(text=text):
                with self.assertRaises(InputError) as ctx:
                    load_json(data)
                self.assertEqual(str(ctx.exception), text)
        with self.assertRaises(InputError):
            parse_payload({"resource": R, "value": [1]})
        with self.assertRaises(InputError):
            parse_payload({"value": []})
        report = json.dumps({"fields": [], "lookups": []}).encode("utf-8")
        ref_path = sample("reference.json")
        code, out, err = run(["--report", "-", "--reference", ref_path], b"{")
        self.assertEqual((code, out, err), (2, "", "error: --report: the file is not valid JSON with unique keys" + chr(10)))
        code, out, err = run(["--report", sample("missing.json"), "--reference", ref_path])
        self.assertEqual((code, out, err), (2, "", "error: --report: cannot read input" + chr(10)))
        code, out, err = run(["--report", "-", "--reference", sample("bad_kind.json")], report)
        self.assertEqual((code, out, err), (2, "", "error: --reference: fields[0] needs a kind from the list of eight" + chr(10)))
        code, out, err = run(pair("report_clean.json") + ["--payload", sample("missing.json")])
        self.assertEqual((code, out, err), (2, "", "error: --payload: cannot read input" + chr(10)))
        usage = "error: expected --report FILE --reference FILE [--payload FILE]" + chr(10)
        for args in ([], ["--report", "a"], ["--reference", "a"], ["--report", "a", "--reference", "b", "--report", "c"], ["--report", "a", "--reference"], ["--report", "", "--reference", "b"], ["--bogus", "a", "--report", "a", "--reference", "b"], ["a", "b"]):
            with self.subTest(args=args):
                self.assertEqual(run(args), [2, "", usage])

    def test_samples_and_exit_codes(self) -> None:
        clean = "errors: 0, warnings: 0" + chr(10) + NOTE + chr(10)
        self.assertEqual(run(pair("report_clean.json") + ["--payload", sample("payload_good.json")]), [0, clean, ""])
        self.assertEqual(run(pair("report_clean.json")), [0, clean, ""])
        code, out, err = run(pair("report_bad.json"))
        self.assertEqual((code, err), (1, ""))
        lines = out.split(chr(10))
        self.assertEqual(lines[0], "error: Dwelling.RoomCount: wrong-type: kind integer needs type Edm.Int16 or Edm.Int32 or Edm.Int64")
        self.assertIn("warning: Dwelling.AskingAmount: precision-differs: declared 10 but the reference suggests 14", lines)
        self.assertIn("error: Dwelling.NumRooms: disallowed-synonym: the name is a listed synonym of reference field RoomCount", lines)
        self.assertIn("error: lookups[8].lookupValue: empty-lookup-field: must be a non-empty string", lines)
        self.assertIn("warning: lookups[1].lookupValue: edit-variation: lookup value Cancelled is within the edit limit 2 of reference Canceled: distance 1 (close)", lines)
        self.assertEqual(lines[-3], "errors: 10, warnings: 7")
        self.assertEqual(lines[-2], NOTE)
        self.assertEqual(len(lines), 20)
        code, out, err = run(pair("report_clean.json") + ["--payload", sample("payload_bad.json")])
        self.assertEqual((code, err), (1, ""))
        lines = out.split(chr(10))
        self.assertEqual(lines[0], "error: Dwelling.RoomCount: int-range: record 0: value is outside the signed Edm.Int16 range -32768 to 32767")
        self.assertIn("warning: Dwelling.AgentNote: string-length: record 0: the value is longer than maxLength 20", lines)
        self.assertEqual(lines[-3], "errors: 11, warnings: 1")
        self.assertTrue(all(32 <= ord(ch) < 127 for ch in out.replace(chr(10), "")))
        warn_only: Doc = {"fields": [fld("Summary", "Edm.String", maxLength=100)], "lookups": []}
        code, out, err = run(["--report", "-", "--reference", sample("reference.json")], json.dumps(warn_only).encode("utf-8"))
        self.assertEqual((code, err, out.split(chr(10))[0][:34]), (0, "", "warning: Dwelling.Summary: length-"))
        odd: Doc = {"resource": R, "value": [{"caf" + chr(233) + "x" * 80: 1}]}
        odd_out = str(run(pair("report_clean.json") + ["--payload", "-"], json.dumps(odd).encode("utf-8"))[1])
        self.assertIn("error: Dwelling.caf?" + "x" * 56 + "...: unadvertised-field", odd_out)

if __name__ == "__main__":
    unittest.main()
