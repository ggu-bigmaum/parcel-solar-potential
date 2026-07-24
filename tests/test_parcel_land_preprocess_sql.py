from pathlib import Path


def _sql_path(filename: str) -> Path:
    return Path(__file__).parents[1] / "sql" / filename


def test_preprocess_dissolves_once_then_sums_subdivided_overlap() -> None:
    sql = _sql_path("agrivoltaic_area_preprocess.sql").read_text(
        encoding="utf-8"
    )

    assert "ST_Subdivide" in sql
    assert "농업진흥구역_union_subdivide_build" in sql
    assert "CREATE INDEX" in sql
    assert "USING gist" in sql
    assert "SUM(" in sql
    assert "ST_Area(" in sql
    assert "ST_Intersection(" in sql
    assert "LEAST(" in sql
    assert (
        sql.count("ST_UnaryUnion(") == 1
    ), "중복 제거 union은 농업진흥구역 전체에 한 번만 적용해야 합니다."
    assert 'DROP TABLE public."농업진흥구역_union_subdivide_build"' in sql
    assert "농업진흥구역 원본이 비어 있습니다" in sql
    assert "영농형 면적 결과가 0건입니다" in sql


def test_required_indexes_only_references_tables_available_before_preprocess(
) -> None:
    sql = _sql_path("required_indexes.sql").read_text(encoding="utf-8")

    assert 'public."연속지적도_영농형면적"' not in sql


def test_required_indexes_cover_every_runner_pnu_lookup() -> None:
    sql = _sql_path("required_indexes.sql").read_text(encoding="utf-8")

    for table in (
        "필지별시나리오_grid_결과",
        "연속지적도_일사량",
        "연속지적도_dist",
    ):
        assert f'ON public."{table}" ("PNU")' in sql


def test_validation_sql_raises_for_empty_or_invalid_results() -> None:
    sql = _sql_path("agrivoltaic_area_validate.sql").read_text(
        encoding="utf-8"
    )

    assert "IF result_count = 0" in sql
    assert "IF invalid_count > 0" in sql
    assert "IF above_parcel_count > 0" in sql
    assert "IF unmatched_count > 0" in sql
    assert sql.count("RAISE EXCEPTION") >= 4
