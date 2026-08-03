"""VS Code의 실행 버튼으로 필지별 태양광 분석을 시작하는 런처."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Sequence

from parcel_land_runner import main as parcel_runner_main


# =====================================================================
# 실행 설정: 평소에는 아래 값만 변경합니다.
# =====================================================================
RUN_ALL = True
TEST_ADM_CODE = "47830"
CONTINUE_ON_ERROR = True
CONFIRM_NATIONWIDE = True

PROJECT_DIR = Path(__file__).resolve().parent
PARAMETER_FILE = (
    PROJECT_DIR.parent
    / "Solar-Potential"
    / "1. Raw Data"
    / "시장잠재량 Parameter_20250205_2025기준_S1.xlsx"
)

_ADM_CODE = re.compile(r"\d{5}")


def build_runner_args(
    *,
    run_all: bool,
    test_adm_code: str,
    parameter_file: Path,
    continue_on_error: bool,
) -> list[str]:
    """상단 실행 설정을 기존 ``parcel_land_runner`` 인자로 변환한다."""
    parameter_path = Path(parameter_file).expanduser().resolve()
    if not parameter_path.is_file():
        raise FileNotFoundError(f"파라미터 파일을 찾을 수 없습니다: {parameter_path}")

    if run_all:
        args = ["--all"]
        if continue_on_error:
            args.append("--continue-on-error")
    else:
        adm_code = str(test_adm_code).strip()
        if _ADM_CODE.fullmatch(adm_code) is None:
            raise ValueError("TEST_ADM_CODE는 숫자 5자리여야 합니다.")
        args = ["--adm-code", adm_code]

    args.extend(["--parameter-file", str(parameter_path)])
    return args


def run_launcher(
    *,
    run_all: bool,
    test_adm_code: str,
    parameter_file: Path,
    continue_on_error: bool,
    confirm_nationwide: bool,
    runner: Callable[[Sequence[str]], int] = parcel_runner_main,
    input_func: Callable[[str], str] = input,
) -> int:
    """설정을 검증하고 기존 필지별 분석기를 실행한다."""
    args = build_runner_args(
        run_all=run_all,
        test_adm_code=test_adm_code,
        parameter_file=parameter_file,
        continue_on_error=continue_on_error,
    )

    if run_all:
        print("실행 모드: 전국")
        if confirm_nationwide:
            answer = input_func("전국 필지별 연산을 시작할까요? [y/N]: ").strip().lower()
            if answer not in {"y", "yes", "예"}:
                print("전국 실행을 취소했습니다.")
                return 0
    else:
        print(f"실행 모드: 테스트 지역 ({test_adm_code})")

    return runner(args)


def main() -> int:
    """파일 상단 설정으로 분석을 실행한다."""
    try:
        return run_launcher(
            run_all=RUN_ALL,
            test_adm_code=TEST_ADM_CODE,
            parameter_file=PARAMETER_FILE,
            continue_on_error=CONTINUE_ON_ERROR,
            confirm_nationwide=CONFIRM_NATIONWIDE,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"설정 오류: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
