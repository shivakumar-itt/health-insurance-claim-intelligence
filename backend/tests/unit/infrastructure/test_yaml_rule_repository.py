"""YAML rule loading: the shipped rule files, and every way a rule file can be wrong."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
import yaml

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.domain.entities import VERIFY_MARKER
from app.domain.enums import RuleId, RuleUnit
from app.domain.ports import RuleRepository
from app.infrastructure.rules.yaml_rule_repository import YamlRuleRepository


def _rule(rule_id: RuleId, **overrides: object) -> dict[str, object]:
    unit = (
        RuleUnit.CATEGORY_LIST
        if rule_id is RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES
        else RuleUnit.MONTHS
    )
    rule: dict[str, object] = {
        "id": rule_id.value,
        "name": f"Synthetic {rule_id.value}",
        "group": "MORATORIUM" if rule_id is RuleId.MORATORIUM_PERIOD else "WAITING_PERIOD",
        "value": ["A", "B"] if unit is RuleUnit.CATEGORY_LIST else 12,
        "unit": unit.value,
        "source": {"document": "Synthetic circular", "clause": "Clause 1", "url": None},
        "effective_date": "2024-01-01",
        "verified": False,
        "verification": None,
        "applicability": {"stages": ["PRE_CLAIM"], "conditions": "Synthetic."},
        "notes": f"{VERIFY_MARKER}: synthetic",
    }
    rule.update(overrides)
    return rule


def _write(folder: Path, name: str, rules: list[dict[str, object]], version: str = "1") -> None:
    (folder / name).write_text(yaml.safe_dump({"version": version, "rules": rules}), "utf-8")


def _complete(folder: Path, *replacements: dict[str, object]) -> None:
    by_id = {rule["id"]: rule for rule in (_rule(rule_id) for rule_id in RuleId)}
    by_id.update({rule["id"]: rule for rule in replacements})
    _write(folder, "rules.yaml", list(by_id.values()))


class TestShippedRuleFiles:
    def test_load_and_none_is_marked_verified(self, settings: Settings) -> None:
        rule_set = YamlRuleRepository(settings.rules_dir).load()
        assert set(rule_set.rules) == set(RuleId)
        assert len(rule_set.unverified()) == len(RuleId), "verify against official text first"

    def test_every_rule_has_source_applicability_and_todo(self, settings: Settings) -> None:
        for rule in YamlRuleRepository(settings.rules_dir).load().rules.values():
            assert rule.source.document
            assert rule.source.clause
            assert rule.applicability.stages
            assert rule.applicability.conditions
            assert VERIFY_MARKER in rule.notes

    def test_version_names_each_file(self, settings: Settings) -> None:
        version = YamlRuleRepository(settings.rules_dir).load().version
        for stem in ("limits", "moratorium", "waiting_periods"):
            assert f"{stem}@" in version


class TestBrokenRuleFiles:
    def test_valid_synthetic_files(self, tmp_path: Path) -> None:
        _complete(tmp_path)
        assert YamlRuleRepository(tmp_path).load().version == "rules@1"

    def test_verified_with_evidence_loads(self, tmp_path: Path) -> None:
        verified = _rule(
            RuleId.MORATORIUM_PERIOD,
            verified=True,
            notes="Checked.",
            source={"document": "Synthetic", "clause": "4.2", "url": "https://example.invalid/x"},
            verification={"verified_on": "2026-12-01", "verified_by": "reviewer"},
        )
        _complete(tmp_path, verified)
        assert YamlRuleRepository(tmp_path).load().get(RuleId.MORATORIUM_PERIOD).verified

    def test_empty_folder(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigurationError, match="No rule files"):
            YamlRuleRepository(tmp_path).load()

    def test_missing_folder(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigurationError, match="No rule files"):
            YamlRuleRepository(tmp_path / "absent").load()

    def test_invalid_yaml(self, tmp_path: Path) -> None:
        (tmp_path / "bad.yaml").write_text("rules: [unclosed", "utf-8")
        with pytest.raises(ConfigurationError, match=r"bad\.yaml: is not valid YAML"):
            YamlRuleRepository(tmp_path).load()

    @pytest.mark.parametrize(
        ("override", "message"),
        [
            ({"id": "NOT_A_RULE"}, "id"),
            ({"unexpected": 1}, "unexpected"),
            ({"unit": "YEARS"}, "unit"),
            ({"applicability": {"stages": [], "conditions": "x"}}, "stages"),
            ({"source": {"document": "x", "clause": "y", "url": "http://insecure"}}, "url"),
        ],
    )
    def test_schema_errors_name_the_problem(
        self, tmp_path: Path, override: dict[str, object], message: str
    ) -> None:
        _write(tmp_path, "rules.yaml", [_rule(RuleId.MORATORIUM_PERIOD, **override)])
        with pytest.raises(ConfigurationError, match=message):
            YamlRuleRepository(tmp_path).load()

    def test_duplicate_rule_id_across_files(self, tmp_path: Path) -> None:
        _complete(tmp_path)
        _write(tmp_path, "extra.yaml", [_rule(RuleId.MORATORIUM_PERIOD)])
        with pytest.raises(ConfigurationError, match="more than once"):
            YamlRuleRepository(tmp_path).load()

    def test_missing_rule(self, tmp_path: Path) -> None:
        _write(tmp_path, "rules.yaml", [_rule(RuleId.MORATORIUM_PERIOD)])
        with pytest.raises(ConfigurationError, match="missing rules"):
            YamlRuleRepository(tmp_path).load()

    @pytest.mark.parametrize(
        ("value", "unit"),
        [
            ("36", "MONTHS"),
            (True, "MONTHS"),
            (12.5, "DAYS"),
            ("abc", "PERCENT"),
            (5, "CATEGORY_LIST"),
        ],
    )
    def test_value_must_match_unit(self, tmp_path: Path, value: object, unit: str) -> None:
        _complete(tmp_path, _rule(RuleId.MORATORIUM_PERIOD, value=value, unit=unit))
        with pytest.raises(ConfigurationError, match="value"):
            YamlRuleRepository(tmp_path).load()

    def test_verified_without_evidence_is_rejected(self, tmp_path: Path) -> None:
        _complete(tmp_path, _rule(RuleId.MORATORIUM_PERIOD, verified=True))
        with pytest.raises(ConfigurationError, match=r"rules\.yaml: Rule MORATORIUM_PERIOD"):
            YamlRuleRepository(tmp_path).load()

    def test_unverified_without_todo_is_rejected(self, tmp_path: Path) -> None:
        _complete(tmp_path, _rule(RuleId.MORATORIUM_PERIOD, notes="Fine."))
        with pytest.raises(ConfigurationError, match="TODO"):
            YamlRuleRepository(tmp_path).load()

    def test_percent_value_is_converted_to_decimal(self, tmp_path: Path) -> None:
        # Not a real rule pairing; checks numeric conversion only.
        _complete(tmp_path, _rule(RuleId.MORATORIUM_PERIOD, value=12.5, unit="PERCENT"))
        assert (
            str(YamlRuleRepository(tmp_path).load().get(RuleId.MORATORIUM_PERIOD).value) == "12.5"
        )


def test_rules_dir_is_resolved_against_project_root(settings: Settings) -> None:
    assert settings.rules_dir.is_absolute()
    assert (settings.rules_dir / "moratorium.yaml").exists()


def test_rule_file_comment_header_documents_status(settings: Settings) -> None:
    for path in settings.rules_dir.glob("*.yaml"):
        header = textwrap.dedent(path.read_text("utf-8")).splitlines()[:10]
        assert any("NOT VERIFIED" in line for line in header), path.name


def test_adapter_satisfies_the_rule_repository_port(settings: Settings) -> None:
    repository: RuleRepository = YamlRuleRepository(settings.rules_dir)  # checked by mypy
    assert repository.load().rules
