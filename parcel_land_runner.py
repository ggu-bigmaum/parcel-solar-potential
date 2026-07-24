"""PostgreSQL 입력을 읽어 필지별 토지형·영농형 시장잠재량을 계산한다.

PostgreSQL은 입력 전용이다. 계산 결과와 처리상태를 DB 테이블에 저장하지
않으며, 전국 서머리는 실행 화면에 출력한다. 선택적 전국 상세 CSV와 이미지는
``parcel_land_reporting.py`` 상단 설정으로 제어한다.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence
from urllib.parse import quote, quote_plus

import numpy as np
import pandas as pd
from dotenv import dotenv_values
from sqlalchemy import URL, create_engine, text
from sqlalchemy.engine import Engine

from parcel_land_calculation import (
    LandParameters,
    calculate_land_potential,
    load_land_parameters,
)
from parcel_land_reporting import (
    NationwideReporter,
    ReportingConfig,
    print_nationwide_summary,
)


_SAFE_IDENTIFIER = re.compile(r"^[A-Za-z0-9_가-힣]+$")
_ADM_CODE = re.compile(r"^\d{5}$")
_DEFAULT_PARAMETER_FILENAME = "시장잠재량 Parameter_20250205_2025기준_S1.xlsx"
_ENV_FILE = Path(__file__).with_name(".env")


def _runtime_environment() -> Mapping[str, str]:
    """프로젝트 .env 위에 프로세스 환경변수를 덮어쓴 설정을 반환한다."""

    file_values = {
        key: value
        for key, value in dotenv_values(_ENV_FILE).items()
        if value is not None
    }
    return {**file_values, **os.environ}


@dataclass(frozen=True)
class DatabaseConfig:
    """환경변수 기반 PostgreSQL 연결 설정."""

    password: str = field(repr=False)
    host: str = "localhost"
    port: int = 5432
    database: str = "Test"
    user: str = "postgres"

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
    ) -> "DatabaseConfig":
        values = _runtime_environment() if env is None else env
        password = values.get("PGPASSWORD")
        if not password:
            raise RuntimeError("필수 환경변수 PGPASSWORD가 설정되지 않았습니다.")
        try:
            port = int(values.get("PGPORT", "5432"))
        except ValueError as exc:
            raise RuntimeError("PGPORT는 정수여야 합니다.") from exc
        return cls(
            password=password,
            host=values.get("PGHOST", "localhost"),
            port=port,
            database=values.get("PGDATABASE", "Test"),
            user=values.get("PGUSER", "postgres"),
        )

    def sqlalchemy_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg2",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )


@dataclass(frozen=True)
class TableConfig:
    """필지 계산에 사용하는 입력 테이블만 정의한다."""

    schema: str = "public"
    source: str = "필지별시나리오_grid_결과"
    irradiance: str = "연속지적도_일사량"
    distance: str = "연속지적도_dist"
    price: str = "연속지적도_개별공시지가"
    agriculture_area: str = "연속지적도_영농형면적"


@dataclass(frozen=True)
class RegionRunResult:
    adm_code: str
    status: str
    row_count: int = 0
    viable_count: int = 0
    missing_irradiance_count: int = 0
    missing_price_count: int = 0
    missing_dist_count: int = 0
    generation_twh: float = 0.0
    capacity_gw: float = 0.0
    elapsed_seconds: float = 0.0
    error_message: str | None = None


class RegionRunError(RuntimeError):
    """비밀번호가 제거된 지역 처리 오류."""


def quote_identifier(identifier: str) -> str:
    """검증한 SQL 식별자만 큰따옴표로 감싼다."""

    if not isinstance(identifier, str) or not _SAFE_IDENTIFIER.fullmatch(
        identifier
    ):
        raise ValueError(f"unsafe SQL identifier: {identifier!r}")
    return f'"{identifier}"'


def _qualified(schema: str, table: str) -> str:
    return f"{quote_identifier(schema)}.{quote_identifier(table)}"


def validate_table_config(tables: TableConfig) -> None:
    values = (
        tables.schema,
        tables.source,
        tables.irradiance,
        tables.distance,
        tables.price,
        tables.agriculture_area,
    )
    for value in values:
        quote_identifier(value)
    if len(set(values[1:])) != len(values[1:]):
        raise ValueError("입력 테이블 역할마다 서로 다른 테이블명이 필요합니다.")


def create_database_engine(config: DatabaseConfig) -> Engine:
    return create_engine(
        config.sqlalchemy_url(),
        future=True,
        connect_args={
            "options": "-c default_transaction_read_only=on",
        },
    )


def build_region_query(tables: TableConfig | None = None):
    """한 행정구역의 계산 입력을 PNU로 결합하는 읽기 전용 SQL."""

    tables = tables or TableConfig()
    validate_table_config(tables)
    source = _qualified(tables.schema, tables.source)
    irradiance = _qualified(tables.schema, tables.irradiance)
    distance = _qualified(tables.schema, tables.distance)
    price = _qualified(tables.schema, tables.price)
    agriculture_area = _qualified(
        tables.schema,
        tables.agriculture_area,
    )

    return text(
        f"""
WITH region AS MATERIALIZED (
    SELECT
        s."PNU",
        s."COL_ADM_SE",
        s."필지면적",
        s."배제면적",
        s."비배제면적"
    FROM {source} AS s
    WHERE s."COL_ADM_SE" = :adm_code
),
region_keys AS MATERIALIZED (
    SELECT DISTINCT r."PNU"
    FROM region AS r
),
price_latest AS MATERIALIZED (
    SELECT DISTINCT ON (p."고유번호")
        p."고유번호" AS "PNU",
        p."공시지가",
        p."기준연도"
    FROM {price} AS p
    JOIN region_keys AS k
      ON k."PNU" = p."고유번호"
    ORDER BY
        p."고유번호",
        p."기준연도" DESC NULLS LAST
)
SELECT
    r."PNU" AS "PNU",
    r."COL_ADM_SE" AS "COL_ADM_SE",
    r."필지면적" AS "필지면적",
    r."배제면적" AS "배제면적",
    r."비배제면적" AS "비배제면적",
    COALESCE(
        agriculture."농업진흥구역면적",
        0.0
    ) AS "농업진흥구역면적",
    solar."일사량_가중평균" AS "일사량",
    distance."dist_가중평균" AS "dist",
    price."공시지가" AS "공시지가",
    price."기준연도" AS "공시지가_기준연도"
FROM region AS r
LEFT JOIN {agriculture_area} AS agriculture
  ON agriculture."PNU" = r."PNU"
LEFT JOIN {irradiance} AS solar
  ON solar."PNU" = r."PNU"
LEFT JOIN {distance} AS distance
  ON distance."PNU" = r."PNU"
LEFT JOIN price_latest AS price
  ON price."PNU" = r."PNU"
ORDER BY r."PNU"
"""
    )


def read_region_frame(
    engine: Engine,
    adm_code: str,
    tables: TableConfig | None = None,
) -> pd.DataFrame:
    query = build_region_query(tables)
    with engine.connect() as connection:
        return pd.read_sql_query(
            query,
            connection,
            params={"adm_code": str(adm_code)},
        )


def validate_source_frame(frame: pd.DataFrame, adm_code: str) -> None:
    """PNU 단위 계산을 깨뜨리는 입력 중복·지역 혼입을 차단한다."""

    required_columns = (
        "PNU",
        "COL_ADM_SE",
        "필지면적",
        "배제면적",
        "비배제면적",
        "농업진흥구역면적",
    )
    missing = [column for column in required_columns if column not in frame]
    if missing:
        raise ValueError(f"source 필수 컬럼이 없습니다: {', '.join(missing)}")
    if frame.empty:
        raise ValueError("요청 지역에서 조회된 필지가 없습니다.")

    pnu = frame["PNU"].astype("string")
    if pnu.isna().any() or pnu.str.strip().eq("").any():
        raise ValueError("source PNU에 NULL 또는 빈 값이 있습니다.")
    duplicated = pnu.duplicated(keep=False)
    if duplicated.any():
        raise ValueError(
            f"source PNU 중복 행이 {int(duplicated.sum()):,}건 있습니다."
        )

    requested_code = str(adm_code)
    source_codes = frame["COL_ADM_SE"].astype("string")
    if (source_codes.isna() | source_codes.ne(requested_code)).any():
        raise ValueError(
            f"source COL_ADM_SE에 요청 코드 {requested_code} 외 값이 있습니다."
        )

    areas: dict[str, pd.Series] = {}
    for column in ("필지면적", "배제면적", "비배제면적"):
        area = pd.to_numeric(frame[column], errors="coerce").astype(float)
        invalid_area = area.isna() | ~np.isfinite(area) | area.lt(0)
        if invalid_area.any():
            raise ValueError(
                f"source {column}은 유한한 0 이상 값이어야 합니다: "
                f"비정상 {int(invalid_area.sum()):,}건"
            )
        areas[column] = area

    balanced = np.isclose(
        areas["필지면적"],
        areas["배제면적"] + areas["비배제면적"],
        rtol=1e-9,
        atol=1e-6,
    )
    if not balanced.all():
        raise ValueError(
            "source 필지면적은 배제면적+비배제면적과 일치해야 합니다: "
            f"불일치 {int((~balanced).sum()):,}건"
        )

    agriculture_area = pd.to_numeric(
        frame["농업진흥구역면적"],
        errors="coerce",
    ).astype(float)
    invalid_agriculture = (
        agriculture_area.isna()
        | ~np.isfinite(agriculture_area)
        | agriculture_area.lt(0)
    )
    if invalid_agriculture.any():
        raise ValueError(
            "source 농업진흥구역면적은 유한한 0 이상 값이어야 합니다: "
            f"비정상 {int(invalid_agriculture.sum()):,}건"
        )
    overlap_tolerance = np.maximum(
        1e-6,
        areas["필지면적"].abs() * 1e-9,
    )
    above_parcel = agriculture_area.gt(
        areas["필지면적"] + overlap_tolerance
    )
    if above_parcel.any():
        raise ValueError(
            "source 농업진흥구역면적은 필지면적을 초과할 수 없습니다: "
            f"초과 {int(above_parcel.sum()):,}건"
        )


def list_adm_codes(
    engine: Engine,
    tables: TableConfig | None = None,
) -> list[str]:
    tables = tables or TableConfig()
    source = _qualified(tables.schema, tables.source)
    query = text(
        f"""
SELECT DISTINCT s."COL_ADM_SE" AS "COL_ADM_SE"
FROM {source} AS s
ORDER BY "COL_ADM_SE" NULLS FIRST
"""
    )
    with engine.connect() as connection:
        frame = pd.read_sql_query(query, connection)
    if frame.empty:
        raise RuntimeError("전국 처리 대상 COL_ADM_SE가 한 건도 없습니다.")

    codes = frame["COL_ADM_SE"].astype("string")
    if codes.isna().any():
        raise RuntimeError("source에 COL_ADM_SE가 NULL인 행이 있습니다.")
    invalid_codes = [
        code for code in codes.tolist() if _ADM_CODE.fullmatch(code) is None
    ]
    if invalid_codes:
        raise RuntimeError(
            "source에 숫자 5자리가 아닌 COL_ADM_SE가 있습니다: "
            + ", ".join(invalid_codes[:10])
        )
    return codes.tolist()


def resolve_parameter_file(
    explicit_path: str | Path | None,
    search_root: str | Path = ".",
) -> Path:
    """명시 경로 또는 현재 S1 파라미터 파일을 선택한다."""

    if explicit_path is not None:
        path = Path(explicit_path)
    else:
        path = (
            Path(search_root)
            / "1. Raw Data"
            / _DEFAULT_PARAMETER_FILENAME
        )
    if not path.is_file():
        raise FileNotFoundError(f"파라미터 파일을 찾을 수 없습니다: {path}")
    return path


def sanitize_error(
    error: BaseException,
    config: DatabaseConfig | None = None,
) -> str:
    """오류 메시지에서 DB 비밀번호 표현을 제거한다."""

    message = str(error)
    if config is None or not config.password:
        return message
    secrets = {
        config.password,
        quote(config.password, safe=""),
        quote_plus(config.password),
    }
    for secret in sorted(secrets, key=len, reverse=True):
        if secret:
            message = message.replace(secret, "***")
    return message


def _numeric_sum(frame: pd.DataFrame, column: str) -> float:
    if column not in frame:
        return 0.0
    values = pd.to_numeric(frame[column], errors="coerce").astype(float)
    return float(values.where(np.isfinite(values)).sum(skipna=True))


def _boolean_count(frame: pd.DataFrame, column: str) -> int:
    if column not in frame:
        return 0
    return int(frame[column].fillna(False).astype(bool).sum())


def _make_region_result(
    adm_code: str,
    frame: pd.DataFrame,
    *,
    elapsed_seconds: float,
) -> RegionRunResult:
    return RegionRunResult(
        adm_code=str(adm_code),
        status="completed",
        row_count=int(len(frame)),
        viable_count=_boolean_count(frame, "경제성통과"),
        missing_irradiance_count=_boolean_count(frame, "누락_일사량"),
        missing_price_count=_boolean_count(frame, "누락_공시지가"),
        missing_dist_count=_boolean_count(frame, "누락_dist"),
        generation_twh=_numeric_sum(
            frame,
            "시장잠재량_토지_발전량(TWh/년)",
        ),
        capacity_gw=_numeric_sum(
            frame,
            "시장잠재량_토지_설비용량(GW)",
        ),
        elapsed_seconds=float(elapsed_seconds),
    )


def _format_region_result(result: RegionRunResult) -> str:
    return (
        f"필지={result.row_count:,}, "
        f"토지_경제성통과={result.viable_count:,}, "
        f"토지_발전량={result.generation_twh:.6f} TWh/년, "
        f"토지_설비용량={result.capacity_gw:.6f} GW, "
        "누락(일사량/공시지가/dist)="
        f"{result.missing_irradiance_count:,}/"
        f"{result.missing_price_count:,}/"
        f"{result.missing_dist_count:,}, "
        f"시간={result.elapsed_seconds:.1f}초"
    )


def calculate_region(
    engine: Engine,
    adm_code: str,
    parameters: LandParameters,
    tables: TableConfig | None = None,
    *,
    database_config: DatabaseConfig | None = None,
) -> tuple[pd.DataFrame, RegionRunResult]:
    """한 지역을 읽고 검증한 뒤 메모리에서만 계산한다."""

    adm_code = str(adm_code)
    started = time.perf_counter()
    try:
        source = read_region_frame(engine, adm_code, tables)
        validate_source_frame(source, adm_code)
        calculated = calculate_land_potential(source, parameters)
        for missing_column, label in (
            ("누락_일사량", "일사량"),
            ("누락_공시지가", "공시지가"),
        ):
            if calculated[missing_column].fillna(True).astype(bool).all():
                raise ValueError(
                    f"{label} 입력이 전체 필지에서 누락되었습니다."
                )
        result = _make_region_result(
            adm_code,
            calculated,
            elapsed_seconds=time.perf_counter() - started,
        )
        return calculated, result
    except Exception as exc:
        raise RegionRunError(
            sanitize_error(exc, database_config)
        ) from None


def has_btree_index(
    engine: Engine,
    schema: str,
    table: str,
    columns: Sequence[str],
    *,
    require_unique: bool = False,
    require_exact_keys: bool = False,
    require_nulls_not_distinct: bool = False,
    required_key_options: Sequence[int] | None = None,
    required_include_columns: Sequence[str] | None = None,
) -> bool:
    """쿼리와 호환되는 유효 B-tree 인덱스가 있는지 확인한다."""

    expected_columns = tuple(columns)
    if not expected_columns:
        raise ValueError("확인할 인덱스 컬럼이 없습니다.")
    statement = text(
        """
SELECT
    i.indisunique AS is_unique,
    i.indnullsnotdistinct AS nulls_not_distinct,
    ARRAY(
        SELECT a.attname
        FROM generate_series(0, i.indnkeyatts - 1) AS key_pos(position)
        JOIN pg_catalog.pg_attribute AS a
          ON a.attrelid = t.oid
         AND a.attnum = i.indkey[key_pos.position]
        ORDER BY key_pos.position
    ) AS key_columns,
    ARRAY(
        SELECT i.indoption[key_pos.position]::integer
        FROM generate_series(0, i.indnkeyatts - 1) AS key_pos(position)
        ORDER BY key_pos.position
    ) AS key_options,
    ARRAY(
        SELECT a.attname
        FROM generate_series(i.indnkeyatts, i.indnatts - 1) AS inc_pos(position)
        JOIN pg_catalog.pg_attribute AS a
          ON a.attrelid = t.oid
         AND a.attnum = i.indkey[inc_pos.position]
        ORDER BY inc_pos.position
    ) AS included_columns,
    ARRAY(
        SELECT opc.opcdefault
        FROM generate_series(0, i.indnkeyatts - 1) AS key_pos(position)
        JOIN pg_catalog.pg_opclass AS opc
          ON opc.oid = i.indclass[key_pos.position]
        ORDER BY key_pos.position
    ) AS key_opclasses_default,
    ARRAY(
        SELECT i.indcollation[key_pos.position] = a.attcollation
        FROM generate_series(0, i.indnkeyatts - 1) AS key_pos(position)
        JOIN pg_catalog.pg_attribute AS a
          ON a.attrelid = t.oid
         AND a.attnum = i.indkey[key_pos.position]
        ORDER BY key_pos.position
    ) AS key_collations_match
FROM pg_catalog.pg_index AS i
JOIN pg_catalog.pg_class AS t
  ON t.oid = i.indrelid
JOIN pg_catalog.pg_namespace AS n
  ON n.oid = t.relnamespace
JOIN pg_catalog.pg_class AS idx
  ON idx.oid = i.indexrelid
JOIN pg_catalog.pg_am AS am
  ON am.oid = idx.relam
WHERE n.nspname = :schema
  AND t.relname = :table
  AND am.amname = 'btree'
  AND i.indisvalid
  AND i.indisready
  AND i.indislive
  AND i.indpred IS NULL
  AND i.indexprs IS NULL
"""
    )
    with engine.connect() as connection:
        rows = connection.execute(
            statement,
            {"schema": schema, "table": table},
        ).mappings().all()

    for row in rows:
        actual_columns = tuple(str(value) for value in row["key_columns"])
        actual_options = tuple(int(value) for value in row["key_options"])
        actual_includes = tuple(
            str(value) for value in row["included_columns"]
        )
        if not all(bool(value) for value in row["key_opclasses_default"]):
            continue
        if not all(bool(value) for value in row["key_collations_match"]):
            continue
        columns_match = (
            actual_columns == expected_columns
            if require_exact_keys
            else actual_columns[: len(expected_columns)] == expected_columns
        )
        if not columns_match:
            continue
        if require_unique and not bool(row["is_unique"]):
            continue
        if require_nulls_not_distinct and not bool(
            row["nulls_not_distinct"]
        ):
            continue
        if (
            required_key_options is not None
            and actual_options != tuple(required_key_options)
        ):
            continue
        if (
            required_include_columns is not None
            and actual_includes != tuple(required_include_columns)
        ):
            continue
        return True
    return False


def _missing_index_specs(
    engine: Engine,
    specs: Sequence[
        tuple[
            str,
            str,
            tuple[str, ...],
            bool,
            bool,
            bool,
            tuple[int, ...] | None,
            tuple[str, ...] | None,
            str,
        ]
    ],
) -> list[str]:
    missing: list[str] = []
    for (
        schema,
        table,
        columns,
        require_unique,
        require_exact_keys,
        require_nulls_not_distinct,
        required_key_options,
        required_include_columns,
        label,
    ) in specs:
        if not has_btree_index(
            engine,
            schema,
            table,
            columns,
            require_unique=require_unique,
            require_exact_keys=require_exact_keys,
            require_nulls_not_distinct=require_nulls_not_distinct,
            required_key_options=required_key_options,
            required_include_columns=required_include_columns,
        ):
            missing.append(label)
    return missing


def check_required_performance_indexes(
    engine: Engine,
    tables: TableConfig | None = None,
) -> list[str]:
    tables = tables or TableConfig()
    return _missing_index_specs(
        engine,
        [
            (
                tables.schema,
                tables.source,
                ("COL_ADM_SE",),
                False,
                False,
                False,
                None,
                None,
                f"{tables.schema}.{tables.source}(COL_ADM_SE)",
            )
        ],
    )


def check_required_integrity_indexes(
    engine: Engine,
    tables: TableConfig | None = None,
) -> list[str]:
    tables = tables or TableConfig()
    return _missing_index_specs(
        engine,
        [
            (
                tables.schema,
                tables.source,
                ("PNU",),
                True,
                True,
                True,
                None,
                None,
                f"{tables.schema}.{tables.source}"
                "(PNU; UNIQUE NULLS NOT DISTINCT)",
            ),
            (
                tables.schema,
                tables.irradiance,
                ("PNU",),
                True,
                True,
                False,
                None,
                None,
                f"{tables.schema}.{tables.irradiance}(PNU; UNIQUE)",
            ),
            (
                tables.schema,
                tables.distance,
                ("PNU",),
                True,
                True,
                False,
                None,
                None,
                f"{tables.schema}.{tables.distance}(PNU; UNIQUE)",
            ),
            (
                tables.schema,
                tables.price,
                ("고유번호", "기준연도"),
                True,
                True,
                True,
                (0, 1),
                ("공시지가",),
                f"{tables.schema}.{tables.price}"
                "(고유번호, 기준연도; UNIQUE NULLS NOT DISTINCT)",
            ),
            (
                tables.schema,
                tables.agriculture_area,
                ("PNU",),
                True,
                True,
                False,
                None,
                None,
                f"{tables.schema}.{tables.agriculture_area}"
                "(PNU; UNIQUE)",
            ),
        ],
    )


def preflight_required_indexes(
    engine: Engine,
    tables: TableConfig | None = None,
    *,
    allow_missing_index: bool = False,
    printer: Callable[[str], None] = print,
) -> list[str]:
    integrity_missing = check_required_integrity_indexes(engine, tables)
    if integrity_missing:
        raise RuntimeError(
            "필수 데이터 유일성 Btree 인덱스가 없습니다: "
            + ", ".join(integrity_missing)
            + ". 유일성 검증은 --allow-missing-index로 우회할 수 없습니다."
        )

    performance_missing = check_required_performance_indexes(engine, tables)
    if not performance_missing:
        return []
    message = (
        "필수 입력 Btree 인덱스가 없습니다: "
        + ", ".join(performance_missing)
    )
    if not allow_missing_index:
        raise RuntimeError(message + ". --allow-missing-index로만 우회할 수 있습니다.")
    printer(f"[WARNING] {message}")
    return performance_missing


def _validate_adm_codes(adm_codes: Sequence[str]) -> list[str]:
    normalized = [str(code) for code in adm_codes]
    if not normalized:
        raise RegionRunError("전국 처리 대상 COL_ADM_SE가 한 건도 없습니다.")
    invalid = [code for code in normalized if _ADM_CODE.fullmatch(code) is None]
    if invalid:
        raise RegionRunError(
            "숫자 5자리가 아닌 COL_ADM_SE가 있습니다: "
            + ", ".join(invalid[:10])
        )
    if len(set(normalized)) != len(normalized):
        raise RegionRunError("전국 처리 COL_ADM_SE 목록에 중복이 있습니다.")
    return normalized


def run_region(
    engine: Engine,
    adm_code: str,
    parameters: LandParameters,
    tables: TableConfig | None = None,
    *,
    reporter: NationwideReporter | None = None,
    allow_missing_index: bool = False,
    database_config: DatabaseConfig | None = None,
    printer: Callable[[str], None] = print,
) -> tuple[RegionRunResult, pd.DataFrame]:
    """한 지역을 계산하고 실행 화면에 해당 지역 서머리를 출력한다."""

    adm_code = str(adm_code)
    if _ADM_CODE.fullmatch(adm_code) is None:
        raise RegionRunError("COL_ADM_SE는 숫자 5자리여야 합니다.")
    active_reporter = reporter or NationwideReporter(
        ReportingConfig(
            save_nationwide_detail=False,
            create_images=False,
        )
    )
    try:
        preflight_required_indexes(
            engine,
            tables,
            allow_missing_index=allow_missing_index,
            printer=printer,
        )
        frame, result = calculate_region(
            engine,
            adm_code,
            parameters,
            tables,
            database_config=database_config,
        )
        active_reporter.consume(frame)
        summary = active_reporter.finalize(success=True)
        print_nationwide_summary(
            summary,
            successful_regions=1,
            failed_regions=0,
            printer=printer,
        )
        printer(
            f"[DONE] COL_ADM_SE={adm_code}, "
            f"{_format_region_result(result)}"
        )
        return result, summary
    except Exception as exc:
        active_reporter.abort()
        safe_error = sanitize_error(exc, database_config)
        raise RegionRunError(safe_error) from None


def run_all_regions(
    engine: Engine,
    adm_codes: Sequence[str],
    parameters: LandParameters,
    tables: TableConfig | None = None,
    *,
    reporter: NationwideReporter,
    allow_missing_index: bool = False,
    continue_on_error: bool = False,
    database_config: DatabaseConfig | None = None,
    printer: Callable[[str], None] = print,
) -> tuple[list[RegionRunResult], pd.DataFrame]:
    """전국을 지역별로 계산하고 성공 지역 지표를 전국 합계로 출력한다."""

    codes = _validate_adm_codes(adm_codes)
    preflight_required_indexes(
        engine,
        tables,
        allow_missing_index=allow_missing_index,
        printer=printer,
    )

    results: list[RegionRunResult] = []
    failed_count = 0
    successful_count = 0
    total = len(codes)
    for index, adm_code in enumerate(codes, start=1):
        printer(f"[{index}/{total}] COL_ADM_SE={adm_code} 시작")
        started = time.perf_counter()
        try:
            frame, result = calculate_region(
                engine,
                adm_code,
                parameters,
                tables,
                database_config=database_config,
            )
        except Exception as exc:
            safe_error = sanitize_error(exc, database_config)
            failed_count += 1
            failed_result = RegionRunResult(
                adm_code,
                "failed",
                elapsed_seconds=time.perf_counter() - started,
                error_message=safe_error,
            )
            results.append(failed_result)
            printer(
                f"[{index}/{total}] COL_ADM_SE={adm_code} 실패: "
                f"{safe_error}"
            )
            if not continue_on_error:
                reporter.abort()
                raise RegionRunError(safe_error) from None
            continue

        try:
            reporter.consume(frame)
        except Exception as exc:
            reporter.abort()
            safe_error = sanitize_error(exc, database_config)
            raise RegionRunError(
                f"COL_ADM_SE={adm_code} 결과 누적 실패: {safe_error}"
            ) from None
        finally:
            del frame

        successful_count += 1
        results.append(result)
        printer(
            f"[{index}/{total}] COL_ADM_SE={adm_code} 완료, "
            f"{_format_region_result(result)}"
        )

    if successful_count == 0:
        reporter.abort()
        raise RegionRunError("성공한 지역이 없어 전국 서머리를 만들 수 없습니다.")

    summary = reporter.finalize(success=failed_count == 0)
    print_nationwide_summary(
        summary,
        successful_regions=successful_count,
        failed_regions=failed_count,
        printer=printer,
    )
    return results, summary


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "PostgreSQL 입력을 읽어 필지별 토지형 시장잠재량을 계산하고 "
            "영농형 기간별 결과와 전국 서머리를 출력"
        )
    )
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--adm-code", help="처리할 숫자 5자리 COL_ADM_SE")
    scope.add_argument("--all", action="store_true", help="전국 COL_ADM_SE 처리")
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="전국 처리 중 실패 지역을 표시하고 다음 지역 계속",
    )
    parser.add_argument(
        "--allow-missing-index",
        action="store_true",
        help=(
            "COL_ADM_SE 성능 인덱스가 없어도 실행 "
            "(UNIQUE 무결성 인덱스는 우회 불가)"
        ),
    )
    parser.add_argument("--parameter-file", type=Path)
    parser.add_argument("--schema", default="public")
    parser.add_argument(
        "--source-table",
        default="필지별시나리오_grid_결과",
    )
    parser.add_argument(
        "--irradiance-table",
        default="연속지적도_일사량",
    )
    parser.add_argument("--distance-table", default="연속지적도_dist")
    parser.add_argument(
        "--price-table",
        default="연속지적도_개별공시지가",
    )
    parser.add_argument(
        "--agriculture-area-table",
        default="연속지적도_영농형면적",
    )
    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.adm_code is not None and _ADM_CODE.fullmatch(args.adm_code) is None:
        parser.error(
            "--adm-code는 숫자 5자리 COL_ADM_SE여야 합니다."
        )
    return args


def _tables_from_args(args: argparse.Namespace) -> TableConfig:
    tables = TableConfig(
        schema=args.schema,
        source=args.source_table,
        irradiance=args.irradiance_table,
        distance=args.distance_table,
        price=args.price_table,
        agriculture_area=args.agriculture_area_table,
    )
    validate_table_config(tables)
    return tables


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    config: DatabaseConfig | None = None
    engine: Engine | None = None
    reporter: NationwideReporter | None = None
    try:
        tables = _tables_from_args(args)
        parameter_path = resolve_parameter_file(args.parameter_file)
        parameters = load_land_parameters(parameter_path)
        config = DatabaseConfig.from_env()
        engine = create_database_engine(config)

        print(f"파라미터: {parameter_path}")
        if args.all:
            preflight_required_indexes(
                engine,
                tables,
                allow_missing_index=args.allow_missing_index,
            )
            adm_codes = list_adm_codes(engine, tables)
            print(f"전국 처리 대상: {len(adm_codes):,}개 COL_ADM_SE")
            reporter = NationwideReporter()
            results, _summary = run_all_regions(
                engine,
                adm_codes,
                parameters,
                tables,
                reporter=reporter,
                allow_missing_index=args.allow_missing_index,
                continue_on_error=args.continue_on_error,
                database_config=config,
            )
            return 1 if any(result.status == "failed" for result in results) else 0

        result, _summary = run_region(
            engine,
            args.adm_code,
            parameters,
            tables,
            allow_missing_index=args.allow_missing_index,
            database_config=config,
        )
        return 0 if result.status == "completed" else 1
    except Exception as exc:
        if reporter is not None:
            try:
                reporter.abort()
            except Exception:
                pass
        print(f"오류: {sanitize_error(exc, config)}", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
