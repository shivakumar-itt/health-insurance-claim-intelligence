"""The analysis config loads and validates strictly (fail fast at startup)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from app.core.errors import ConfigurationError
from app.core.settings import PROJECT_ROOT
from app.domain.enums import CaseStage, DocumentType, PolicyQuestion, RetrievalTopic
from app.infrastructure.config.yaml_analysis_config import YamlAnalysisConfigLoader

REAL_FILE = PROJECT_ROOT / "config" / "analysis.yaml"


def _raw() -> dict[str, object]:
    loaded = yaml.safe_load(REAL_FILE.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _load(tmp_path: Path, raw: object) -> None:
    path = tmp_path / "analysis.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    YamlAnalysisConfigLoader(path).load()


def test_real_config_is_complete() -> None:
    config = YamlAnalysisConfigLoader(REAL_FILE).load()
    assert set(config.retrieval_queries) == set(RetrievalTopic)
    assert set(config.questions) == set(PolicyQuestion)
    assert set(config.required_documents) == set(CaseStage)
    assert DocumentType.POLICY not in config.fields_by_document_type
    assert config.alerts
    assert config.next_steps


def test_missing_topic_query(tmp_path: Path) -> None:
    raw = _raw()
    retrieval = raw["retrieval"]
    assert isinstance(retrieval, dict)
    del retrieval["queries"]["EXCLUSIONS"]
    with pytest.raises(ConfigurationError, match="EXCLUSIONS"):
        _load(tmp_path, raw)


def test_unknown_placeholder(tmp_path: Path) -> None:
    raw = _raw()
    questions = raw["questions"]
    assert isinstance(questions, dict)
    questions["TREATMENT_EXCLUDED"]["statement"] = "Excludes {procedure}."
    with pytest.raises(ConfigurationError, match="procedure"):
        _load(tmp_path, raw)


def test_unknown_key_and_unknown_enum(tmp_path: Path) -> None:
    raw = _raw()
    raw["surprise"] = 1
    with pytest.raises(ConfigurationError, match="surprise"):
        _load(tmp_path, raw)
    raw = _raw()
    alerts = raw["alerts"]
    assert isinstance(alerts, list)
    alerts[0]["when"] = {"reasons": ["NOT_A_REASON"]}
    with pytest.raises(ConfigurationError):
        _load(tmp_path, raw)


def test_every_claim_document_type_listed(tmp_path: Path) -> None:
    raw = _raw()
    extraction = raw["extraction"]
    assert isinstance(extraction, dict)
    del extraction["fields_by_document_type"]["OTHER"]
    with pytest.raises(ConfigurationError, match="OTHER"):
        _load(tmp_path, raw)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot be read"):
        YamlAnalysisConfigLoader(tmp_path / "absent.yaml").load()
