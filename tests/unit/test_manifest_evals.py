"""Unit tests - M1: SKILL.md manifest parsing and evals.json IO."""

import pytest

from driftwatch.m1_adapters.evals_io import (
    EvalsFormatError,
    parse_evals_content,
    write_evals_content,
)
from driftwatch.m1_adapters.manifest import ManifestError, parse_manifest

VALID = """---
name: my-skill
description: Does useful work
version: 1.2.0
license: Apache-2.0
---

## Usage
1. Step one
2. Step two
"""


class TestManifest:
    def test_valid(self):
        m = parse_manifest(VALID, "skills/my/SKILL.md")
        assert m.name == "my-skill"
        assert m.description == "Does useful work"
        assert m.version == "1.2.0"
        assert "Step one" in m.body
        assert m.has_usage

    def test_missing_frontmatter(self):
        with pytest.raises(ManifestError, match="frontmatter"):
            parse_manifest("# just markdown\n")

    def test_empty_content(self):
        with pytest.raises(ManifestError, match="empty"):
            parse_manifest("   \n")

    def test_missing_name(self):
        bad = VALID.replace("name: my-skill\n", "")
        with pytest.raises(ManifestError, match="name"):
            parse_manifest(bad)

    def test_invalid_yaml(self):
        bad = "---\nname: [unclosed\n---\nbody"
        with pytest.raises(ManifestError, match="YAML"):
            parse_manifest(bad)

    def test_description_optional(self):
        no_desc = "---\nname: x\n---\nbody"
        m = parse_manifest(no_desc)
        assert m.description == ""

    def test_to_meta(self):
        meta = parse_manifest(VALID).to_meta()
        assert meta["name"] == "my-skill"
        assert meta["has_description"] is True
        assert meta["fields"]["version"] == "1.2.0"


GOOD_EVALS = """{
  "version": 1,
  "cases": [
    {"id": "a", "name": "A", "prompt": "do a",
     "expected": {"must_contain": ["ok"]}},
    {"id": "b", "name": "B", "prompt": "do b",
     "expected": {"must_not_contain": ["nope"]}, "weight": 0.5}
  ]
}
"""


class TestEvalsIO:
    def test_parse_valid(self):
        cases = parse_evals_content(GOOD_EVALS)
        assert [c["id"] for c in cases] == ["a", "b"]
        assert cases[1].get("weight") == 0.5

    def test_invalid_json(self):
        with pytest.raises(EvalsFormatError, match="JSON"):
            parse_evals_content("{not json")

    def test_empty(self):
        with pytest.raises(EvalsFormatError, match="empty"):
            parse_evals_content("")

    def test_top_level_not_object(self):
        with pytest.raises(EvalsFormatError, match="top level"):
            parse_evals_content("[1,2,3]")

    def test_cases_not_list(self):
        with pytest.raises(EvalsFormatError, match="cases"):
            parse_evals_content('{"version": 1}')

    def test_duplicate_ids(self):
        dup = GOOD_EVALS.replace('"id": "b"', '"id": "a"')
        with pytest.raises(EvalsFormatError, match="duplicate"):
            parse_evals_content(dup)

    def test_case_missing_fields(self):
        bad = '{"version":1, "cases": [{"id": "a"}]}'
        with pytest.raises(EvalsFormatError):
            parse_evals_content(bad)

    def test_writer_roundtrip(self):
        cases = parse_evals_content(GOOD_EVALS)
        out = write_evals_content(cases)
        again = parse_evals_content(out)
        assert [c["id"] for c in again] == ["a", "b"]
        assert again[0]["prompt"] == "do a"
