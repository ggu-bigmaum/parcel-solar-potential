from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import parcel_land_reporting as reporting


def _market_frame(
    *,
    generation: float = 1.0,
    capacity: float = 2.0,
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "PNU": ["4783036037113010001"],
            "COL_ADM_SE": ["47830"],
            "시장잠재량_토지_발전량(TWh/년)": [generation],
            "시장잠재량_토지_설비용량(GW)": [capacity],
        }
    )


def test_accumulator_pairs_metrics_and_preserves_suffix() -> None:
    frame = pd.DataFrame(
        {
            "시장잠재량_영농형_8년_발전량(TWh/년)": [1.0, 2.0],
            "시장잠재량_영농형_8년_설비용량(GW)": [3.0, 4.0],
            "시장잠재량_영농형_20년_발전량(TWh/년)_고정가계약": [
                5.0,
                0.0,
            ],
            "시장잠재량_영농형_20년_설비용량(GW)_고정가계약": [
                6.0,
                7.0,
            ],
            "무관한_설비용량(GW)": [999.0, 999.0],
        }
    )
    accumulator = reporting.NationwideSummaryAccumulator()

    accumulator.add_frame(frame)

    assert accumulator.to_frame().to_dict("records") == [
        {
            "구분": "시장잠재량_영농형_8년",
            "발전량(TWh/년)": 3.0,
            "설비용량(GW)": 7.0,
        },
        {
            "구분": "시장잠재량_영농형_20년_고정가계약",
            "발전량(TWh/년)": 5.0,
            "설비용량(GW)": 13.0,
        },
    ]


def test_accumulator_rejects_unpaired_market_metric() -> None:
    accumulator = reporting.NationwideSummaryAccumulator()

    with pytest.raises(ValueError, match="발전량·설비용량.*짝"):
        accumulator.add_frame(
            pd.DataFrame(
                {
                    "시장잠재량_영농형_8년_발전량(TWh/년)": [1.0],
                }
            )
        )


@pytest.mark.parametrize("invalid_value", [np.inf, -np.inf, np.nan, "잘못된값"])
def test_accumulator_rejects_nonfinite_market_metric(
    invalid_value: object,
) -> None:
    accumulator = reporting.NationwideSummaryAccumulator()
    frame = _market_frame()
    frame["시장잠재량_토지_발전량(TWh/년)"] = frame[
        "시장잠재량_토지_발전량(TWh/년)"
    ].astype(object)
    frame.loc[0, "시장잠재량_토지_발전량(TWh/년)"] = invalid_value

    with pytest.raises(ValueError, match="유한한 숫자"):
        accumulator.add_frame(frame)


def test_accumulator_rejects_negative_market_metric() -> None:
    accumulator = reporting.NationwideSummaryAccumulator()

    with pytest.raises(ValueError, match="0 이상"):
        accumulator.add_frame(_market_frame(generation=-0.1))


def test_accumulator_adds_regions_and_ignores_nonfinite_values() -> None:
    accumulator = reporting.NationwideSummaryAccumulator()
    accumulator.add_frame(_market_frame(generation=1.25, capacity=0.5))
    accumulator.add_frame(_market_frame(generation=2.75, capacity=3.5))

    assert accumulator.to_frame().to_dict("records") == [
        {
            "구분": "시장잠재량_토지",
            "발전량(TWh/년)": 4.0,
            "설비용량(GW)": 4.0,
        }
    ]


def test_accumulator_rejects_region_with_missing_metric_pair() -> None:
    accumulator = reporting.NationwideSummaryAccumulator()
    first = _market_frame()
    first["시장잠재량_영농형_8년_발전량(TWh/년)"] = [3.0]
    first["시장잠재량_영농형_8년_설비용량(GW)"] = [4.0]
    accumulator.add_frame(first)

    with pytest.raises(ValueError, match="지역별 컬럼 구성이 다릅니다"):
        accumulator.add_frame(_market_frame())


def test_accumulator_rejects_frame_without_market_potential_metrics() -> None:
    accumulator = reporting.NationwideSummaryAccumulator()

    with pytest.raises(ValueError, match="시장잠재량.*컬럼"):
        accumulator.add_frame(pd.DataFrame({"PNU": ["1"], "값": [3]}))


def test_console_summary_is_printed_without_creating_a_file(tmp_path: Path) -> None:
    lines: list[str] = []
    summary = pd.DataFrame(
        {
            "구분": ["시장잠재량_토지"],
            "발전량(TWh/년)": [1.234567],
            "설비용량(GW)": [2.345678],
        }
    )

    reporting.print_nationwide_summary(
        summary,
        successful_regions=228,
        failed_regions=1,
        printer=lines.append,
    )

    output = "\n".join(lines)
    assert "전국 시장잠재량 서머리" in output
    assert "성공 지역=228" in output
    assert "실패 지역=1" in output
    assert "시장잠재량_토지" in output
    assert "1.2346" in output
    assert list(tmp_path.iterdir()) == []


def test_detail_writer_appends_one_header_and_atomically_finishes(
    tmp_path: Path,
) -> None:
    final_path = tmp_path / "nested" / "전국상세.csv"
    first = pd.DataFrame({"PNU": ["1"], "값": [10]})
    second = pd.DataFrame({"PNU": ["2"], "값": [20]})

    with reporting.NationwideDetailCsvWriter(
        final_path,
        enabled=True,
    ) as writer:
        writer.append(first)
        writer.append(second)
        assert not final_path.exists()
        writer.finalize()

    raw = final_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8-sig").count("PNU,값") == 1
    loaded = pd.read_csv(
        final_path,
        encoding="utf-8-sig",
        dtype={"PNU": "string"},
    )
    assert loaded.to_dict("records") == [
        {"PNU": "1", "값": 10},
        {"PNU": "2", "값": 20},
    ]


def test_detail_writer_does_not_use_slow_pandas_csv_writer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        pd.DataFrame,
        "to_csv",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("pandas to_csv must not be used")
        ),
    )
    final_path = tmp_path / "전국상세.csv"

    with reporting.NationwideDetailCsvWriter(
        final_path,
        enabled=True,
    ) as writer:
        writer.append(pd.DataFrame({"PNU": ["1"], "값": [10.5]}))
        writer.finalize()

    assert pd.read_csv(
        final_path,
        encoding="utf-8-sig",
        dtype={"PNU": "string"},
    ).to_dict("records") == [{"PNU": "1", "값": 10.5}]


def test_disabled_detail_writer_creates_nothing(tmp_path: Path) -> None:
    final_path = tmp_path / "not-created" / "전국상세.csv"

    with reporting.NationwideDetailCsvWriter(
        final_path,
        enabled=False,
    ) as writer:
        writer.append(_market_frame())
        writer.finalize()

    assert not final_path.parent.exists()


def test_detail_writer_rejects_column_drift_and_leaves_no_final_file(
    tmp_path: Path,
) -> None:
    final_path = tmp_path / "전국상세.csv"

    with pytest.raises(ValueError, match="컬럼 구성이 다릅니다"):
        with reporting.NationwideDetailCsvWriter(
            final_path,
            enabled=True,
        ) as writer:
            writer.append(pd.DataFrame({"PNU": ["1"], "값": [10]}))
            writer.append(pd.DataFrame({"값": [20], "PNU": ["2"]}))

    assert not final_path.exists()
    assert list(tmp_path.iterdir()) == []


def test_reporter_defaults_do_not_create_output_or_image_folders(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=False,
        create_images=False,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    summary = reporter.finalize(success=True)

    assert summary.loc[0, "발전량(TWh/년)"] == 1.0
    assert not config.output_folder.exists()
    assert not config.image_folder.exists()


def test_reporter_uses_combined_parcel_detail_filename(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=True,
        create_images=False,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    reporter.finalize(success=True)

    assert (
        config.output_folder / "필지별_전국상세결과.csv"
    ).is_file()


def test_reporter_detail_csv_contains_only_ids_and_market_metrics(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=True,
        create_images=False,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    frame = _market_frame()
    frame["LCOE_토지(원/kWh)"] = [123.4]
    frame["비배제면적"] = [987.6]
    reporter = reporting.NationwideReporter(config)

    reporter.consume(frame)
    reporter.finalize(success=True)

    loaded = pd.read_csv(
        config.output_folder / "필지별_전국상세결과.csv",
        encoding="utf-8-sig",
        dtype={"PNU": "string", "COL_ADM_SE": "string"},
    )
    assert loaded.columns.tolist() == [
        "PNU",
        "COL_ADM_SE",
        "시장잠재량_토지_발전량(TWh/년)",
        "시장잠재량_토지_설비용량(GW)",
    ]


def test_reporter_aborts_detail_file_when_nationwide_run_failed(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=True,
        create_images=False,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    reporter.finalize(success=False)

    assert not (
        config.output_folder / "필지별_전국상세결과.csv"
    ).exists()
    assert list(config.output_folder.iterdir()) == []


def test_reporter_failure_removes_previous_fixed_name_outputs(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=True,
        create_images=True,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    detail_path = config.output_folder / "필지별_전국상세결과.csv"
    image_path = config.image_folder / "필지별_전국서머리.png"
    detail_path.parent.mkdir(parents=True)
    image_path.parent.mkdir(parents=True)
    detail_path.write_text("previous", encoding="utf-8")
    image_path.write_bytes(b"previous")
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    reporter.finalize(success=False)

    assert not detail_path.exists()
    assert not image_path.exists()


def test_reporter_abort_cleans_temporary_detail_without_summary(
    tmp_path: Path,
) -> None:
    config = reporting.ReportingConfig(
        save_nationwide_detail=True,
        create_images=False,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    reporter.abort()

    assert list(config.output_folder.iterdir()) == []


def test_reporter_creates_image_only_when_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[pd.DataFrame, Path]] = []
    monkeypatch.setattr(
        reporting,
        "create_nationwide_summary_image",
        lambda summary, path: calls.append((summary.copy(), path)) or path,
    )
    config = reporting.ReportingConfig(
        save_nationwide_detail=False,
        create_images=True,
        output_folder=tmp_path / "2. Output",
        image_folder=tmp_path / "3. Image",
    )
    reporter = reporting.NationwideReporter(config)
    reporter.consume(_market_frame())

    reporter.finalize(success=True)

    assert len(calls) == 1
    final_path = config.image_folder / "필지별_전국서머리.png"
    assert calls[0][1] != final_path
    assert calls[0][1].parent == config.image_folder
    assert calls[0][1].suffix == ".png"
    assert final_path.is_file()


def test_summary_image_is_written_as_png_in_requested_folder(
    tmp_path: Path,
) -> None:
    summary = pd.DataFrame(
        {
            "구분": ["시장잠재량_영농형_8년", "시장잠재량_토지"],
            "발전량(TWh/년)": [1.0, 2.0],
            "설비용량(GW)": [3.0, 4.0],
        }
    )
    output_path = tmp_path / "3. Image" / "전국서머리.png"

    result = reporting.create_nationwide_summary_image(
        summary,
        output_path,
    )

    assert result == output_path
    assert output_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
