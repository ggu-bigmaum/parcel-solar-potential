from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import parcel_land_runner as runner


def _sample_frame(adm_code: str = "47830") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "PNU": ["4783036037113010001"],
            "COL_ADM_SE": [adm_code],
            "필지면적": [8541.9965],
            "배제면적": [8541.9795],
            "비배제면적": [0.0170],
            "농업진흥구역면적": [4270.99825],
            "일사량": [3.7979],
            "dist": [40.35],
            "공시지가": [1960.0],
            "공시지가_기준연도": [2026],
        }
    )


def _calculated_frame(adm_code: str = "47830") -> pd.DataFrame:
    return _sample_frame(adm_code).assign(
        **{
            "시장잠재량_토지_발전량(TWh/년)": [1.25],
            "시장잠재량_토지_설비용량(GW)": [2.5],
            "경제성통과": [True],
            "누락_일사량": [False],
            "누락_공시지가": [False],
            "누락_dist": [False],
        }
    )


def _land_parameters() -> runner.LandParameters:
    return runner.LandParameters(
        average_capacity_factor=0.1538,
        degradation_rate=0.0045,
        discount_rate=0.045,
        om_inflation=0.018,
        rec_price=68.31,
        fixed_contract_rec_price=68.31,
        rec_weight_land=1.0,
        smp_price=86.35,
        fixed_contract_smp_price=86.35,
        system_efficiency=0.95,
        module_efficiency=0.2276,
        installation_cost_per_kw=1_210_000.0,
        agrivoltaic_installation_cost_20_per_kw=1_258_000.0,
        agrivoltaic_installation_cost_8_per_kw=1_258_000.0,
        required_area_m2_per_kw=8.7,
        annual_om_cost_per_kw=18_300.0,
        agrivoltaic_annual_om_cost_20_per_kw=23_700.0,
        agrivoltaic_annual_om_cost_8_per_kw=23_700.0,
        average_irradiance=3.78622,
        rent_rate=0.05,
        land_area_ratio=0.333,
        agrivoltaic_area_ratio_20=0.215,
        agrivoltaic_area_ratio_8=0.215,
        official_price_realization_ratio=0.7,
    )


class _FakeReporter:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def consume(self, frame: pd.DataFrame) -> None:
        self.events.append(f"report:{frame.iloc[0]['COL_ADM_SE']}")

    def finalize(self, *, success: bool) -> pd.DataFrame:
        self.events.append(f"finalize:{success}")
        return pd.DataFrame(
            {
                "구분": ["시장잠재량_토지"],
                "발전량(TWh/년)": [2.5],
                "설비용량(GW)": [5.0],
            }
        )

    def abort(self) -> None:
        self.events.append("abort")


def test_database_config_requires_password_and_hides_it() -> None:
    with pytest.raises(RuntimeError, match="PGPASSWORD"):
        runner.DatabaseConfig.from_env({})

    config = runner.DatabaseConfig.from_env(
        {
            "PGPASSWORD": "top-secret",
            "PGHOST": "db.local",
            "PGPORT": "5433",
            "PGDATABASE": "Test",
            "PGUSER": "postgres",
        }
    )
    assert config.port == 5433
    assert config.host == "db.local"
    assert "top-secret" not in repr(config)
    assert config.sqlalchemy_url().password == "top-secret"


def test_database_config_loads_project_env_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            (
                "PGHOST=db.from.file",
                "PGPORT=5544",
                "PGDATABASE=ParcelTest",
                "PGUSER=parcel_user",
                "PGPASSWORD=file-secret",
            )
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "_ENV_FILE", env_file)
    for key in (
        "PGHOST",
        "PGPORT",
        "PGDATABASE",
        "PGUSER",
        "PGPASSWORD",
    ):
        monkeypatch.delenv(key, raising=False)

    config = runner.DatabaseConfig.from_env()

    assert config.host == "db.from.file"
    assert config.port == 5544
    assert config.database == "ParcelTest"
    assert config.user == "parcel_user"
    assert config.password == "file-secret"


def test_process_environment_overrides_project_env_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "PGHOST=db.from.file\nPGPASSWORD=file-secret\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(runner, "_ENV_FILE", env_file)
    monkeypatch.setenv("PGHOST", "db.from.process")
    monkeypatch.setenv("PGPASSWORD", "process-secret")

    config = runner.DatabaseConfig.from_env()

    assert config.host == "db.from.process"
    assert config.password == "process-secret"


def test_database_engine_enforces_read_only_transactions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(runner, "create_engine", fake_create_engine)

    runner.create_database_engine(
        runner.DatabaseConfig(password="top-secret")
    )

    assert captured["connect_args"] == {
        "options": "-c default_transaction_read_only=on"
    }


@pytest.mark.parametrize(
    "identifier",
    ["public;DROP TABLE x", 'x"y', "with space", "x-y"],
)
def test_identifier_validation_rejects_sql_injection(identifier: str) -> None:
    with pytest.raises(ValueError, match="unsafe SQL identifier"):
        runner.quote_identifier(identifier)


def test_region_query_uses_bound_code_and_latest_price() -> None:
    sql = str(runner.build_region_query())

    assert ':adm_code' in sql
    assert "47830" not in sql
    assert 'WHERE s."COL_ADM_SE" = :adm_code' in sql
    assert 'DISTINCT ON (p."고유번호")' in sql
    assert 'p."기준연도" DESC NULLS LAST' in sql
    assert 'LEFT JOIN "public"."연속지적도_일사량"' in sql
    assert 'LEFT JOIN "public"."연속지적도_dist"' in sql
    assert 'LEFT JOIN "public"."연속지적도_영농형면적"' in sql
    assert 'agriculture."PNU" = r."PNU"' in sql
    assert re.search(
        r'COALESCE\(\s*agriculture\."농업진흥구역면적",\s*0\.0\s*\)',
        sql,
    )
    assert '"농업진흥구역면적"' in sql
    assert "ST_Intersects" not in sql
    assert "ST_Intersection" not in sql
    assert "geom" not in sql.lower()


def test_validate_source_rejects_duplicate_pnu_and_invalid_area() -> None:
    duplicate = pd.concat([_sample_frame(), _sample_frame()], ignore_index=True)
    with pytest.raises(ValueError, match="PNU.*중복"):
        runner.validate_source_frame(duplicate, "47830")

    invalid_area = _sample_frame()
    invalid_area.loc[0, "비배제면적"] = np.inf
    with pytest.raises(ValueError, match="비배제면적.*유한한 0 이상"):
        runner.validate_source_frame(invalid_area, "47830")


@pytest.mark.parametrize("column", ["필지면적", "배제면적"])
def test_validate_source_rejects_invalid_supporting_area(column: str) -> None:
    invalid_area = _sample_frame()
    invalid_area.loc[0, column] = -1

    with pytest.raises(ValueError, match=f"{column}.*유한한 0 이상"):
        runner.validate_source_frame(invalid_area, "47830")


def test_validate_source_rejects_inconsistent_area_balance() -> None:
    inconsistent = _sample_frame()
    inconsistent.loc[0, "비배제면적"] = 100.0

    with pytest.raises(ValueError, match="필지면적.*배제면적.*비배제면적"):
        runner.validate_source_frame(inconsistent, "47830")


@pytest.mark.parametrize("bad_area", [-1.0, np.inf, np.nan])
def test_validate_source_rejects_invalid_agriculture_overlap(
    bad_area: float,
) -> None:
    invalid = _sample_frame()
    invalid.loc[0, "농업진흥구역면적"] = bad_area

    with pytest.raises(ValueError, match="농업진흥구역면적.*유한한 0 이상"):
        runner.validate_source_frame(invalid, "47830")


def test_validate_source_rejects_agriculture_overlap_above_parcel() -> None:
    invalid = _sample_frame()
    invalid.loc[0, "농업진흥구역면적"] = invalid.loc[0, "필지면적"] + 1.0

    with pytest.raises(ValueError, match="농업진흥구역면적.*필지면적"):
        runner.validate_source_frame(invalid, "47830")


def test_validate_source_rejects_empty_or_mixed_region() -> None:
    with pytest.raises(ValueError, match="조회된 필지가 없습니다"):
        runner.validate_source_frame(_sample_frame().iloc[0:0], "47830")

    mixed = _sample_frame("11110")
    with pytest.raises(ValueError, match="COL_ADM_SE.*47830"):
        runner.validate_source_frame(mixed, "47830")


def test_parameter_file_resolution_uses_exact_current_s1(tmp_path: Path) -> None:
    raw = tmp_path / "1. Raw Data"
    raw.mkdir()
    expected = raw / "시장잠재량 Parameter_20250205_2025기준_S1.xlsx"
    expected.touch()
    (raw / "시장잠재량 Parameter_newer.xlsx").touch()

    assert runner.resolve_parameter_file(None, tmp_path) == expected


def test_list_adm_codes_rejects_null_and_invalid_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class _Engine:
        def connect(self):
            return _Connection()

    monkeypatch.setattr(
        runner.pd,
        "read_sql_query",
        lambda *_args, **_kwargs: pd.DataFrame(
            {"COL_ADM_SE": [None, "ddl"]}
        ),
    )

    with pytest.raises(RuntimeError, match="NULL"):
        runner.list_adm_codes(_Engine())


def test_cli_all_is_read_only_and_no_longer_requires_write() -> None:
    args = runner.parse_args(["--all"])

    assert args.all is True
    assert not hasattr(args, "write")
    assert not hasattr(args, "resume")
    with pytest.raises(SystemExit):
        runner.parse_args(["--all", "--write"])


@pytest.mark.parametrize("invalid_code", ["ddl", "4783", "478300", "47A30"])
def test_cli_rejects_invalid_adm_code(invalid_code: str) -> None:
    with pytest.raises(SystemExit):
        runner.parse_args(["--adm-code", invalid_code])


def test_calculate_region_reads_validates_and_calculates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    source = _sample_frame()
    calculated = _calculated_frame()
    monkeypatch.setattr(
        runner,
        "read_region_frame",
        lambda *_args, **_kwargs: events.append("read") or source,
    )
    monkeypatch.setattr(
        runner,
        "validate_source_frame",
        lambda frame, code: events.append(f"validate:{code}:{len(frame)}"),
    )
    monkeypatch.setattr(
        runner,
        "calculate_land_potential",
        lambda frame, _parameters: events.append("calculate") or calculated,
    )

    frame, result = runner.calculate_region(
        object(),
        "47830",
        _land_parameters(),
    )

    assert frame is calculated
    assert events == ["read", "validate:47830:1", "calculate"]
    assert result.status == "completed"
    assert result.row_count == 1
    assert result.viable_count == 1
    assert result.generation_twh == 1.25
    assert result.capacity_gw == 2.5


@pytest.mark.parametrize("missing_column", ["누락_일사량", "누락_공시지가"])
def test_calculate_region_rejects_completely_missing_core_input(
    monkeypatch: pytest.MonkeyPatch,
    missing_column: str,
) -> None:
    calculated = _calculated_frame()
    calculated[missing_column] = True
    monkeypatch.setattr(
        runner,
        "read_region_frame",
        lambda *_args, **_kwargs: _sample_frame(),
    )
    monkeypatch.setattr(
        runner,
        "calculate_land_potential",
        lambda *_args, **_kwargs: calculated,
    )

    with pytest.raises(runner.RegionRunError, match="전체 필지"):
        runner.calculate_region(object(), "47830", _land_parameters())


def test_region_progress_labels_land_metrics_and_missing_counts() -> None:
    result = runner.RegionRunResult(
        adm_code="47830",
        status="completed",
        row_count=10,
        viable_count=7,
        missing_irradiance_count=2,
        missing_price_count=3,
        missing_dist_count=4,
        generation_twh=1.25,
        capacity_gw=2.5,
        elapsed_seconds=6.0,
    )

    message = runner._format_region_result(result)

    assert "토지_경제성통과=7" in message
    assert "토지_발전량=1.250000" in message
    assert "토지_설비용량=2.500000" in message
    assert "누락(일사량/공시지가/dist)=2/3/4" in message


def test_run_all_calculates_reports_and_finalizes_in_region_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    reporter = _FakeReporter(events)
    monkeypatch.setattr(
        runner,
        "preflight_required_indexes",
        lambda *_args, **_kwargs: events.append("preflight") or [],
    )

    def fake_calculate(_engine, code, *_args, **_kwargs):
        events.append(f"calculate:{code}")
        return (
            _calculated_frame(code),
            runner.RegionRunResult(code, "completed", row_count=1),
        )

    monkeypatch.setattr(runner, "calculate_region", fake_calculate)

    results, summary = runner.run_all_regions(
        object(),
        ["11110", "47830"],
        _land_parameters(),
        reporter=reporter,
        printer=lambda _message: None,
    )

    assert [result.adm_code for result in results] == ["11110", "47830"]
    assert summary.loc[0, "구분"] == "시장잠재량_토지"
    assert events == [
        "preflight",
        "calculate:11110",
        "report:11110",
        "calculate:47830",
        "report:47830",
        "finalize:True",
    ]


def test_run_all_continue_on_error_prints_success_summary_and_aborts_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    output: list[str] = []
    reporter = _FakeReporter(events)
    monkeypatch.setattr(
        runner,
        "preflight_required_indexes",
        lambda *_args, **_kwargs: [],
    )

    def fake_calculate(_engine, code, *_args, **_kwargs):
        if code == "11110":
            raise RuntimeError("broken")
        return (
            _calculated_frame(code),
            runner.RegionRunResult(code, "completed", row_count=1),
        )

    monkeypatch.setattr(runner, "calculate_region", fake_calculate)

    results, _summary = runner.run_all_regions(
        object(),
        ["11110", "47830"],
        _land_parameters(),
        reporter=reporter,
        continue_on_error=True,
        printer=output.append,
    )

    assert [result.status for result in results] == ["failed", "completed"]
    assert events == ["report:47830", "finalize:False"]
    assert any("[1/2]" in line and "실패" in line for line in output)


def test_run_all_aborts_reporter_and_raises_when_region_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    reporter = _FakeReporter(events)
    monkeypatch.setattr(
        runner,
        "preflight_required_indexes",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(
        runner,
        "calculate_region",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("broken")
        ),
    )

    with pytest.raises(runner.RegionRunError, match="broken"):
        runner.run_all_regions(
            object(),
            ["47830"],
            _land_parameters(),
            reporter=reporter,
            printer=lambda _message: None,
        )

    assert events == ["abort"]


def test_read_only_runner_contains_no_db_output_or_status_path() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")

    forbidden = (
        '"--write"',
        '"--resume"',
        "to_sql(",
        "CREATE TABLE",
        "DELETE FROM",
        "pg_advisory",
        "ensure_write_tables",
        "mark_region_processing",
        "replace_region_output",
    )
    for token in forbidden:
        assert token not in source


def test_btree_check_rejects_nondefault_opclass() -> None:
    class _Mappings:
        def all(self):
            return [
                {
                    "is_unique": True,
                    "nulls_not_distinct": True,
                    "key_columns": ["PNU"],
                    "key_options": [0],
                    "included_columns": [],
                    "key_opclasses_default": [False],
                    "key_collations_match": [True],
                }
            ]

    class _Result:
        def mappings(self):
            return _Mappings()

    class _Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args, **_kwargs):
            return _Result()

    class _Engine:
        def connect(self):
            return _Connection()

    assert not runner.has_btree_index(
        _Engine(),
        "public",
        "source",
        ("PNU",),
        require_unique=True,
        require_exact_keys=True,
    )


def test_integrity_index_check_requires_unique_agriculture_area_pnu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "has_btree_index",
        lambda *_args, **_kwargs: False,
    )

    missing = runner.check_required_integrity_indexes(object())

    assert (
        "public.연속지적도_영농형면적(PNU; UNIQUE)"
        in missing
    )


def test_preflight_never_bypasses_missing_integrity_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "check_required_integrity_indexes",
        lambda *_args, **_kwargs: ["source(PNU; UNIQUE)"],
    )
    monkeypatch.setattr(
        runner,
        "check_required_performance_indexes",
        lambda *_args, **_kwargs: [],
    )

    with pytest.raises(RuntimeError, match="유일성.*우회"):
        runner.preflight_required_indexes(
            object(),
            allow_missing_index=True,
            printer=lambda _message: None,
        )


def test_error_sanitization_removes_database_password() -> None:
    config = runner.DatabaseConfig(password="top-secret")

    sanitized = runner.sanitize_error(
        RuntimeError("connection failed: top-secret"),
        config,
    )

    assert "top-secret" not in sanitized
    assert "***" in sanitized


def test_table_config_has_input_tables_only() -> None:
    tables = runner.TableConfig()

    assert tables.source == "필지별시나리오_grid_결과"
    assert tables.agriculture_area == "연속지적도_영농형면적"
    assert not hasattr(tables, "output")
    assert not hasattr(tables, "status")


def test_land_parameter_change_does_not_require_run_signature() -> None:
    parameters = _land_parameters()

    assert replace(parameters, rent_rate=0.06).rent_rate == 0.06
    assert not hasattr(runner, "build_run_signature")
    assert re.fullmatch(r"\d{5}", "47830")
