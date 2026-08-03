from pathlib import Path

import pytest

import run_parcel_analysis as launcher


def test_build_runner_args_defaults_to_nationwide(tmp_path):
    parameter_file = tmp_path / "parameters.xlsx"
    parameter_file.touch()

    args = launcher.build_runner_args(
        run_all=True,
        test_adm_code="47830",
        parameter_file=parameter_file,
        continue_on_error=True,
    )

    assert args == [
        "--all",
        "--continue-on-error",
        "--parameter-file",
        str(parameter_file),
    ]


def test_build_runner_args_uses_test_region_when_nationwide_is_disabled(tmp_path):
    parameter_file = tmp_path / "parameters.xlsx"
    parameter_file.touch()

    args = launcher.build_runner_args(
        run_all=False,
        test_adm_code="47830",
        parameter_file=parameter_file,
        continue_on_error=True,
    )

    assert args == [
        "--adm-code",
        "47830",
        "--parameter-file",
        str(parameter_file),
    ]


def test_build_runner_args_rejects_invalid_test_region(tmp_path):
    parameter_file = tmp_path / "parameters.xlsx"
    parameter_file.touch()

    with pytest.raises(ValueError, match="숫자 5자리"):
        launcher.build_runner_args(
            run_all=False,
            test_adm_code="4783",
            parameter_file=parameter_file,
            continue_on_error=True,
        )


def test_build_runner_args_rejects_missing_parameter_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="파라미터 파일"):
        launcher.build_runner_args(
            run_all=True,
            test_adm_code="47830",
            parameter_file=tmp_path / "missing.xlsx",
            continue_on_error=True,
        )


def test_run_launcher_can_cancel_nationwide_execution(tmp_path):
    parameter_file = tmp_path / "parameters.xlsx"
    parameter_file.touch()
    called = False

    def fake_runner(_args):
        nonlocal called
        called = True
        return 0

    result = launcher.run_launcher(
        run_all=True,
        test_adm_code="47830",
        parameter_file=parameter_file,
        continue_on_error=True,
        confirm_nationwide=True,
        runner=fake_runner,
        input_func=lambda _prompt: "n",
    )

    assert result == 0
    assert called is False


def test_run_launcher_calls_existing_runner_after_confirmation(tmp_path):
    parameter_file = tmp_path / "parameters.xlsx"
    parameter_file.touch()
    received = []

    def fake_runner(args):
        received.extend(args)
        return 7

    result = launcher.run_launcher(
        run_all=True,
        test_adm_code="47830",
        parameter_file=parameter_file,
        continue_on_error=True,
        confirm_nationwide=True,
        runner=fake_runner,
        input_func=lambda _prompt: "y",
    )

    assert result == 7
    assert received[:2] == ["--all", "--continue-on-error"]
