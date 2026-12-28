"""RuleRepository adapter: loads regulatory rules from ``config/rules/*.yaml``.

File shape is validated strictly here (unknown keys, wrong types). Business invariants -
value matches unit, verified rules carry verification evidence, unverified rules carry a
TODO(verify) note, every RuleId is present - are enforced by the domain ``Rule``/``RuleSet``.
Any problem raises ConfigurationError naming the file, so the app fails fast at startup.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import ConfigurationError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import (
    Rule,
    RuleApplicability,
    RuleSet,
    RuleSource,
    RuleValue,
    RuleVerification,
)
from app.domain.enums import CaseStage, RuleGroup, RuleId, RuleUnit

logger = logging.getLogger(__name__)

RULE_FILE_PATTERN: Final = "*.yaml"
VERSION_SEPARATOR: Final = ","
DURATION_UNITS: Final = frozenset({RuleUnit.MONTHS, RuleUnit.DAYS})
DECIMAL_UNITS: Final = frozenset({RuleUnit.PERCENT, RuleUnit.AMOUNT_INR})


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _SourceFile(_Strict):
    document: str = Field(min_length=1)
    clause: str = Field(min_length=1)
    url: str | None = Field(default=None, pattern=r"^https://")


class _VerificationFile(_Strict):
    verified_on: date
    verified_by: str = Field(min_length=1)


class _ApplicabilityFile(_Strict):
    stages: list[CaseStage] = Field(min_length=1)
    conditions: str = Field(min_length=1)
    policy_periods_starting_on_or_after: date | None = None


class _RuleFile(_Strict):
    id: RuleId
    name: str = Field(min_length=1)
    group: RuleGroup
    # bool first: otherwise YAML `true` would be coerced to 1 and slip through as a number.
    value: bool | int | float | str | list[str]
    unit: RuleUnit
    source: _SourceFile
    effective_date: date
    verified: bool
    verification: _VerificationFile | None = None
    applicability: _ApplicabilityFile
    notes: str = ""


class _RulesDocument(_Strict):
    version: str = Field(min_length=1)
    rules: list[_RuleFile] = Field(min_length=1)


class YamlRuleRepository:
    def __init__(self, rules_dir: Path) -> None:
        self._rules_dir = rules_dir

    def load(self) -> RuleSet:
        files = sorted(self._rules_dir.glob(RULE_FILE_PATTERN))
        if not files:
            msg = f"No rule files ({RULE_FILE_PATTERN}) found in {self._rules_dir}"
            raise ConfigurationError(msg)
        rules: dict[RuleId, Rule] = {}
        versions: list[str] = []
        for path in files:
            document = _read(path)
            versions.append(f"{path.stem}@{document.version}")
            for entry in document.rules:
                if entry.id in rules:
                    msg = f"{path.name}: rule {entry.id.value} is defined more than once"
                    raise ConfigurationError(msg)
                rules[entry.id] = _to_rule(entry, document.version, path)
        rule_set = RuleSet(rules=rules, version=VERSION_SEPARATOR.join(versions))
        logger.info(
            "Regulatory rules loaded",
            extra={
                CONTEXT_KEY: {
                    "version": rule_set.version,
                    "rule_count": len(rules),
                    "unverified": sorted(rule.id.value for rule in rule_set.unverified()),
                }
            },
        )
        return rule_set


def _read(path: Path) -> _RulesDocument:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return _RulesDocument.model_validate(raw)
    except OSError as exc:
        msg = f"{path.name}: cannot be read ({exc.strerror})"
        raise ConfigurationError(msg) from exc
    except yaml.YAMLError as exc:
        msg = f"{path.name}: is not valid YAML"
        raise ConfigurationError(msg) from exc
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        msg = f"{path.name}: invalid rule file ({problems})"
        raise ConfigurationError(msg) from exc


def _to_rule(entry: _RuleFile, version: str, path: Path) -> Rule:
    try:
        return Rule(
            id=entry.id,
            name=entry.name,
            group=entry.group,
            value=_convert_value(entry),
            unit=entry.unit,
            source=RuleSource(entry.source.document, entry.source.clause, entry.source.url),
            effective_date=entry.effective_date,
            verified=entry.verified,
            applicability=RuleApplicability(
                stages=frozenset(entry.applicability.stages),
                conditions=entry.applicability.conditions,
                policy_periods_starting_on_or_after=(
                    entry.applicability.policy_periods_starting_on_or_after
                ),
            ),
            rules_version=version,
            notes=entry.notes,
            verification=(
                None
                if entry.verification is None
                else RuleVerification(
                    entry.verification.verified_on, entry.verification.verified_by
                )
            ),
        )
    except ConfigurationError as exc:
        msg = f"{path.name}: {exc.message}"
        raise ConfigurationError(msg) from exc


def _convert_value(entry: _RuleFile) -> RuleValue:
    """Convert the YAML value to the type its unit requires (no silent coercion of bad types)."""
    value, unit = entry.value, entry.unit
    if unit in DURATION_UNITS and isinstance(value, int) and not isinstance(value, bool):
        return value
    if unit in DECIMAL_UNITS and isinstance(value, int | float | str):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            pass
    if unit is RuleUnit.CATEGORY_LIST and isinstance(value, list):
        return tuple(value)
    msg = f"Rule {entry.id.value} value does not match unit {unit.value}"
    raise ConfigurationError(msg)
