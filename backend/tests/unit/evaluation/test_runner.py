from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from tests.evaluation import runner
from tests.evaluation.reporting import EvaluationReport


def test_export_command_writes_one_folder_per_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert runner.main(["export", str(tmp_path), "--cases", "PRE-01, PRE-02"]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["PRE-01", "PRE-02"]
    assert "Wrote 2 case folder(s)" in capsys.readouterr().out


def test_unknown_case_ids_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown case ids"):
        runner.main(["export", str(tmp_path), "--cases", "PRE-99"])


def test_a_configuration_error_ends_the_run_with_a_message_and_no_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing_key(args: argparse.Namespace, settings: Settings) -> EvaluationReport:
        del args, settings
        msg = "Set the language model key in .env"
        raise ConfigurationError(msg)

    monkeypatch.setattr(runner, "Settings", lambda: SimpleNamespace(log_level="INFO"))
    monkeypatch.setattr(runner, "configure_logging", lambda level: None)
    monkeypatch.setitem(runner.RUNNERS, "system", missing_key)
    code = runner.main(["system", "--output", str(tmp_path)])
    assert code == runner.CONFIGURATION_ERROR_EXIT
    assert "Set the language model key" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
