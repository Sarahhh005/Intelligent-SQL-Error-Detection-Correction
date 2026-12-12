"""The parts of scripts/e2e_verify.py that do not need Docker."""
import importlib.util
import json
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((ROOT / "schemas" / "query_event.schema.json").read_text(encoding="utf-8"))


def _load_script():
    spec = importlib.util.spec_from_file_location("e2e_verify", ROOT / "scripts" / "e2e_verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_sample_event_is_schema_valid():
    event = json.loads((ROOT / "data" / "samples" / "sample_event.json").read_text(encoding="utf-8"))
    jsonschema.validate(event, SCHEMA)


def test_generated_events_are_valid_unique_and_duplicates_reuse_ids():
    e2e = _load_script()
    events, dups = e2e.make_events("t", 25, dup_every=10)
    for e in events:
        jsonschema.validate(e, SCHEMA)
    ids = [e["event_id"] for e in events]
    assert len(set(ids)) == 25
    assert len(dups) == 3 and all(d["event_id"] in ids for d in dups)


def test_check_records_pass_and_fail():
    e2e = _load_script()
    e2e.results.clear()
    assert e2e.check("a", True) and not e2e.check("b", False, "why")
    assert [r["passed"] for r in e2e.results] == [True, False]
