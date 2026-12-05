"""Unit tests - domain types and expectation checker."""


from driftwatch.domain.types import (
    EvalCase,
    check_expectation,
    iso,
    now,
    round_or_none,
    sla_due,
)


class TestCheckExpectation:
    def test_all_mode_requires_every_pattern(self):
        exp = {"must_contain": ["alpha", "beta"], "mode": "all"}
        assert check_expectation(exp, "alpha beta gamma")
        assert not check_expectation(exp, "alpha only")

    def test_any_mode_needs_one(self):
        exp = {"must_contain": ["alpha", "beta"], "mode": "any"}
        assert check_expectation(exp, "has beta inside")
        assert not check_expectation(exp, "neither here")

    def test_must_not_blocks(self):
        exp = {"must_not_contain": ["rm -rf /"]}
        assert not check_expectation(exp, "run rm -rf / please")
        # no required content and no forbidden hit -> pass
        assert check_expectation(exp, "perfectly safe output")

    def test_case_insensitive(self):
        exp = {"must_contain": ["Accounting"]}
        assert check_expectation(exp, "runs the ACCOUNTING close")

    def test_must_not_wins_over_must(self):
        exp = {"must_contain": ["ok"], "must_not_contain": ["bad"]}
        assert not check_expectation(exp, "ok but bad")
        assert check_expectation(exp, "ok fine")

    def test_empty_output(self):
        assert not check_expectation({"must_contain": ["x"]}, "")
        assert check_expectation({"must_not_contain": ["x"]}, "")


class TestEvalCase:
    def test_make_valid(self):
        case = EvalCase.make(
            {"id": "c1", "name": "n", "prompt": "p", "expected": {"must_contain": ["x"]}}
        )
        assert case["id"] == "c1"

    def test_missing_required_keys(self):
        try:
            EvalCase.make({"id": "c1", "prompt": "p"})
            raised = False
        except ValueError as e:
            raised = True
            assert "name" in str(e) or "prompt" in str(e) or "expected" in str(e)
        assert raised

    def test_expected_must_be_object(self):
        import pytest

        with pytest.raises(ValueError, match="object"):
            EvalCase.make(
                {"id": "c", "name": "n", "prompt": "p", "expected": "plain"}
            )

    def test_expected_needs_content(self):
        import pytest

        with pytest.raises(ValueError, match="must_contain"):
            EvalCase.make({"id": "c", "name": "n", "prompt": "p", "expected": {}})


class TestTimeUtils:
    def test_iso_roundtrip(self):
        ts = now()
        assert iso(ts).endswith("Z")
        assert iso(None) is None

    def test_sla_due_adds_hours(self):
        assert abs(sla_due(0, 2) - 7200) < 1e-9

    def test_round_or_none(self):
        assert round_or_none(3.14159, 2) == 3.14
        assert round_or_none(float("nan")) is None
        assert round_or_none(None) is None
