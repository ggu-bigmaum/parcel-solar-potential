"""필지별 계산 결과의 전국 서머리와 선택적 파일 출력을 담당한다.

기본 설정에서는 전국 서머리를 메모리에서만 만들며 파일이나 폴더를 생성하지
않는다. 전국 상세 CSV와 이미지는 상단 설정을 ``True``로 바꾼 경우에만
생성한다.
"""

from __future__ import annotations

import os
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as arrow_csv


SAVE_NATIONWIDE_DETAIL = False
CREATE_IMAGES = False
OUTPUT_FOLDER = Path("2. Output")
IMAGE_FOLDER = Path("3. Image")

GENERATION_TOKEN = "발전량(TWh/년)"
CAPACITY_TOKEN = "설비용량(GW)"
_MARKET_PREFIX = "시장잠재량"
_DETAIL_ID_COLUMNS = ("PNU", "COL_ADM_SE")


def _split_metric_column(column: str) -> tuple[str, str] | None:
    """시장잠재량 컬럼을 서머리 구분과 지표 토큰으로 나눈다."""

    if _MARKET_PREFIX not in column:
        return None
    for metric in (GENERATION_TOKEN, CAPACITY_TOKEN):
        if metric not in column:
            continue
        before, after = column.split(metric, 1)
        category = before.rstrip("_")
        suffix = after.strip("_")
        if suffix:
            category = f"{category}_{suffix}"
        return category, metric
    return None


def find_market_potential_columns(
    columns: Iterable[object],
) -> list[tuple[str, str, str]]:
    """(원본 컬럼, 서머리 구분, 지표 토큰) 목록을 입력 순서대로 반환한다."""

    matches: list[tuple[str, str, str]] = []
    for raw_column in columns:
        column = str(raw_column)
        parsed = _split_metric_column(column)
        if parsed is None:
            continue
        category, metric = parsed
        matches.append((column, category, metric))
    return matches


def select_nationwide_detail_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """기존 결과 CSV처럼 식별자와 시장잠재량 지표만 선택한다."""

    missing_ids = [
        column for column in _DETAIL_ID_COLUMNS if column not in frame
    ]
    if missing_ids:
        raise ValueError(
            "전국 상세 CSV 식별자 컬럼이 없습니다: "
            + ", ".join(missing_ids)
        )
    metric_columns = [
        column
        for column, _category, _metric
        in find_market_potential_columns(frame.columns)
    ]
    if not metric_columns:
        raise ValueError(
            "전국 상세 CSV에 저장할 시장잠재량 컬럼이 없습니다."
        )
    return frame.loc[:, [*_DETAIL_ID_COLUMNS, *metric_columns]]


class NationwideSummaryAccumulator:
    """지역별 DataFrame의 시장잠재량 지표 합계를 전국 단위로 누적한다."""

    def __init__(self) -> None:
        self._totals: defaultdict[tuple[str, str], float] = defaultdict(float)
        self._category_order: list[str] = []
        self._metric_columns: tuple[str, ...] | None = None

    def add_frame(self, frame: pd.DataFrame) -> None:
        matches = find_market_potential_columns(frame.columns)
        if not matches:
            raise ValueError(
                "시장잠재량 발전량·설비용량 컬럼이 없습니다."
            )

        metrics_by_category: defaultdict[str, set[str]] = defaultdict(set)
        for _column, category, metric in matches:
            metrics_by_category[category].add(metric)
        unpaired = [
            category
            for category, metrics in metrics_by_category.items()
            if metrics != {GENERATION_TOKEN, CAPACITY_TOKEN}
        ]
        if unpaired:
            raise ValueError(
                "시장잠재량 발전량·설비용량 컬럼의 짝이 맞지 않습니다: "
                + ", ".join(unpaired)
            )

        metric_columns = tuple(column for column, _category, _metric in matches)
        if self._metric_columns is None:
            self._metric_columns = metric_columns
        elif metric_columns != self._metric_columns:
            raise ValueError(
                "시장잠재량 지역별 컬럼 구성이 다릅니다. "
                f"기준={list(self._metric_columns)}, "
                f"현재={list(metric_columns)}"
            )

        for column, category, metric in matches:
            if category not in self._category_order:
                self._category_order.append(category)
            values = pd.to_numeric(frame[column], errors="coerce").astype(float)
            if not np.isfinite(values).all():
                raise ValueError(
                    f"{column}은 모두 유한한 숫자여야 합니다."
                )
            if values.lt(0).any():
                raise ValueError(f"{column}은 모두 0 이상이어야 합니다.")
            self._totals[(category, metric)] += float(values.sum())

    def to_frame(self) -> pd.DataFrame:
        if not self._totals:
            raise ValueError(
                "전국 서머리를 만들 시장잠재량 지표가 없습니다."
            )
        records = [
            {
                "구분": category,
                GENERATION_TOKEN: self._totals.get(
                    (category, GENERATION_TOKEN),
                    0.0,
                ),
                CAPACITY_TOKEN: self._totals.get(
                    (category, CAPACITY_TOKEN),
                    0.0,
                ),
            }
            for category in self._category_order
        ]
        return pd.DataFrame.from_records(
            records,
            columns=["구분", GENERATION_TOKEN, CAPACITY_TOKEN],
        )


def print_nationwide_summary(
    summary: pd.DataFrame,
    *,
    successful_regions: int,
    failed_regions: int,
    printer: Callable[[str], None] = print,
) -> None:
    """전국 서머리를 별도 파일 없이 Python 실행 화면에 출력한다."""

    display = summary.copy()
    for column in (GENERATION_TOKEN, CAPACITY_TOKEN):
        if column in display:
            display[column] = pd.to_numeric(
                display[column],
                errors="coerce",
            ).round(4)

    printer("")
    printer("=" * 80)
    printer(
        "전국 시장잠재량 서머리 "
        f"(성공 지역={successful_regions:,}, 실패 지역={failed_regions:,})"
    )
    printer("=" * 80)
    printer(display.to_string(index=False))
    printer("=" * 80)


class NationwideDetailCsvWriter:
    """지역별 결과를 하나의 전국 CSV 임시 파일에 순차적으로 기록한다."""

    def __init__(self, final_path: str | Path, *, enabled: bool) -> None:
        self.final_path = Path(final_path)
        self.enabled = bool(enabled)
        self._temporary_path: Path | None = None
        self._columns: tuple[object, ...] | None = None
        self._finalized = False

    def __enter__(self) -> "NationwideDetailCsvWriter":
        return self

    def __exit__(self, exc_type, _exc, _traceback) -> bool:
        if exc_type is not None or not self._finalized:
            self.abort()
        return False

    def _ensure_temporary_path(self) -> Path:
        if self._temporary_path is not None:
            return self._temporary_path
        self.final_path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{self.final_path.stem}_",
            suffix=".tmp",
            dir=self.final_path.parent,
            delete=False,
        )
        handle.close()
        self._temporary_path = Path(handle.name)
        return self._temporary_path

    def append(self, frame: pd.DataFrame) -> None:
        if not self.enabled:
            return

        columns = tuple(frame.columns)
        if self._columns is None:
            self._columns = columns
            write_header = True
        elif columns != self._columns:
            raise ValueError(
                "전국 상세 CSV의 지역별 컬럼 구성이 다릅니다. "
                f"기준={list(self._columns)}, 현재={list(columns)}"
            )
        else:
            write_header = False

        temporary_path = self._ensure_temporary_path()
        table = pa.Table.from_pandas(frame, preserve_index=False)
        with temporary_path.open("ab") as sink:
            if write_header:
                sink.write(b"\xef\xbb\xbf")
                sink.write(
                    (
                        ",".join(str(column) for column in columns)
                        + "\n"
                    ).encode("utf-8")
                )
            arrow_csv.write_csv(
                table,
                sink,
                write_options=arrow_csv.WriteOptions(
                    include_header=False,
                ),
            )

    def finalize(self) -> None:
        if not self.enabled:
            self._finalized = True
            return
        if self._temporary_path is None:
            raise ValueError("전국 상세 CSV에 기록된 지역 결과가 없습니다.")
        os.replace(self._temporary_path, self.final_path)
        self._temporary_path = None
        self._finalized = True

    def abort(self) -> None:
        if self._temporary_path is not None:
            self._temporary_path.unlink(missing_ok=True)
            self._temporary_path = None
        if self.enabled:
            self.final_path.unlink(missing_ok=True)


@dataclass(frozen=True)
class ReportingConfig:
    save_nationwide_detail: bool = SAVE_NATIONWIDE_DETAIL
    create_images: bool = CREATE_IMAGES
    output_folder: Path = OUTPUT_FOLDER
    image_folder: Path = IMAGE_FOLDER

    def __post_init__(self) -> None:
        object.__setattr__(self, "output_folder", Path(self.output_folder))
        object.__setattr__(self, "image_folder", Path(self.image_folder))


def create_nationwide_summary_image(
    summary: pd.DataFrame,
    output_path: str | Path,
) -> Path:
    """크기 차이가 큰 전국 합계를 읽기 쉬운 가로 막대그래프로 저장한다."""

    import matplotlib

    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False

    labels = (
        summary["구분"]
        .astype(str)
        .str.removeprefix("시장잠재량_")
        .str.replace("_", " ", regex=False)
    )
    height = max(5.5, len(summary) * 0.85)
    figure, axes = plt.subplots(
        1,
        2,
        figsize=(16, height),
        sharey=True,
    )
    palette = ["#2f6f9f", "#78b7c5", "#59a14f", "#f28e2b", "#e15759"]

    for axis, metric, unit in (
        (axes[0], GENERATION_TOKEN, "TWh/년"),
        (axes[1], CAPACITY_TOKEN, "GW"),
    ):
        values = pd.to_numeric(summary[metric], errors="raise").astype(float)
        bars = axis.barh(labels, values, color=palette[: len(summary)])
        axis.set_title(f"전국 시장잠재량 {metric.split('(')[0]}")
        axis.set_xlabel(f"{unit} (symlog 축)")
        axis.set_xscale("symlog", linthresh=0.1)
        axis.grid(axis="x", which="both", alpha=0.25)
        axis.bar_label(
            bars,
            labels=[f"{value:,.4f}" for value in values],
            padding=4,
            fontsize=9,
        )
        upper_limit = max(float(values.max()) * 1.35, 1.0)
        axis.set_xlim(0, upper_limit)
        ticks = [
            tick
            for tick in (0.0, 0.1, 1.0, 10.0, 100.0, 1_000.0, 10_000.0)
            if tick <= upper_limit
        ]
        axis.set_xticks(ticks)
        axis.set_xticklabels(
            [
                "0" if tick == 0 else f"{tick:,.1f}".rstrip("0").rstrip(".")
                for tick in ticks
            ]
        )

    axes[0].invert_yaxis()

    figure.tight_layout()
    figure.savefig(output, dpi=220, bbox_inches="tight")
    plt.close(figure)
    return output


class NationwideReporter:
    """전국 지표 누적과 선택적 상세·이미지 출력을 한 곳에서 조정한다."""

    def __init__(self, config: ReportingConfig | None = None) -> None:
        self.config = config or ReportingConfig()
        self.accumulator = NationwideSummaryAccumulator()
        self._detail_path = (
            self.config.output_folder / "필지별_전국상세결과.csv"
        )
        self._image_path = (
            self.config.image_folder / "필지별_전국서머리.png"
        )
        self.detail_writer = NationwideDetailCsvWriter(
            self._detail_path,
            enabled=self.config.save_nationwide_detail,
        )
        self._finalized = False

    def consume(self, frame: pd.DataFrame) -> None:
        if self._finalized:
            raise RuntimeError("이미 완료된 reporter에는 결과를 추가할 수 없습니다.")
        self.accumulator.add_frame(frame)
        if self.config.save_nationwide_detail:
            self.detail_writer.append(
                select_nationwide_detail_frame(frame)
            )

    def summary_frame(self) -> pd.DataFrame:
        return self.accumulator.to_frame()

    def abort(self) -> None:
        """완료 전 임시 파일과 오인 가능한 고정 파일명 결과를 제거한다."""

        self.detail_writer.abort()
        if self.config.create_images:
            self._image_path.unlink(missing_ok=True)
        self._finalized = True

    def finalize(self, *, success: bool) -> pd.DataFrame:
        if self._finalized:
            raise RuntimeError("reporter가 이미 완료되었습니다.")
        temporary_image_path: Path | None = None
        try:
            summary = self.summary_frame()
            if success and self.config.create_images:
                self._image_path.parent.mkdir(parents=True, exist_ok=True)
                handle = tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=f".{self._image_path.stem}_",
                    suffix=".png",
                    dir=self._image_path.parent,
                    delete=False,
                )
                handle.close()
                temporary_image_path = Path(handle.name)
                create_nationwide_summary_image(
                    summary,
                    temporary_image_path,
                )
            if success:
                self.detail_writer.finalize()
                if temporary_image_path is not None:
                    os.replace(temporary_image_path, self._image_path)
                    temporary_image_path = None
            else:
                self.detail_writer.abort()
                if self.config.create_images:
                    self._image_path.unlink(missing_ok=True)
        except Exception:
            self.detail_writer.abort()
            if temporary_image_path is not None:
                temporary_image_path.unlink(missing_ok=True)
            if self.config.create_images:
                self._image_path.unlink(missing_ok=True)
            raise
        self._finalized = True
        return summary
