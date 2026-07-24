from dataclasses import FrozenInstanceError, replace

import numpy as np
import pandas as pd
import pytest

from parcel_land_calculation import (
    LandParameters,
    calculate_land_potential,
    load_land_parameters,
)


ADDED_COLUMNS = [
    "CapacityFactor",
    "임대료_기준가(원/kW/년)",
    "토지임대료_20년(원/kW)",
    "운영비_토지_20년(원/kW)",
    "발전량_토지_20년(Wh/kW)",
    "LCOE_토지(원/kWh)",
    "경제성임계값_토지(원/kWh)",
    "시장잠재량_토지_발전량(TWh/년)",
    "시장잠재량_토지_설비용량(GW)",
    "경제성통과",
    "누락_일사량",
    "누락_공시지가",
    "누락_dist",
    "농업진흥구역_겹침비율",
    "영농형_비배제면적",
    "토지임대료_8년(원/kW)",
    "토지임대료_23년(원/kW)",
    "운영비_영농형_8년(원/kW)",
    "운영비_영농형_20년(원/kW)",
    "운영비_영농형_23년(원/kW)",
    "발전량_영농형_8년(Wh/kW)",
    "발전량_영농형_20년(Wh/kW)",
    "발전량_영농형_23년(Wh/kW)",
    "LCOE_영농형_8년(원/kWh)",
    "LCOE_영농형_20년(원/kWh)",
    "LCOE_영농형_23년(원/kWh)",
    "경제성임계값_영농형(원/kWh)",
    "경제성임계값_영농형_8년_고정가계약(원/kWh)",
    "경제성임계값_영농형_20년_고정가계약(원/kWh)",
    "경제성임계값_영농형_23년_고정가계약(원/kWh)",
    "시장잠재량_영농형_8년_발전량(TWh/년)",
    "시장잠재량_영농형_8년_설비용량(GW)",
    "시장잠재량_영농형_8년_발전량(TWh/년)_고정가계약",
    "시장잠재량_영농형_8년_설비용량(GW)_고정가계약",
    "시장잠재량_영농형_20년_발전량(TWh/년)",
    "시장잠재량_영농형_20년_설비용량(GW)",
    "시장잠재량_영농형_20년_발전량(TWh/년)_고정가계약",
    "시장잠재량_영농형_20년_설비용량(GW)_고정가계약",
    "시장잠재량_영농형_23년_발전량(TWh/년)",
    "시장잠재량_영농형_23년_설비용량(GW)",
    "시장잠재량_영농형_23년_발전량(TWh/년)_고정가계약",
    "시장잠재량_영농형_23년_설비용량(GW)_고정가계약",
    "경제성통과_영농형_8년",
    "경제성통과_영농형_8년_고정가계약",
    "경제성통과_영농형_20년",
    "경제성통과_영농형_20년_고정가계약",
    "경제성통과_영농형_23년",
    "경제성통과_영농형_23년_고정가계약",
]


@pytest.fixture
def parameters() -> LandParameters:
    return LandParameters(
        average_capacity_factor=0.2,
        degradation_rate=0.01,
        discount_rate=0.05,
        om_inflation=0.02,
        rec_price=1_000.0,
        fixed_contract_rec_price=1_100.0,
        rec_weight_land=1.0,
        smp_price=1_000.0,
        fixed_contract_smp_price=1_100.0,
        system_efficiency=0.9,
        module_efficiency=0.2,
        installation_cost_per_kw=100.0,
        agrivoltaic_installation_cost_20_per_kw=120.0,
        agrivoltaic_installation_cost_8_per_kw=130.0,
        required_area_m2_per_kw=10.0,
        annual_om_cost_per_kw=5.0,
        agrivoltaic_annual_om_cost_20_per_kw=6.0,
        agrivoltaic_annual_om_cost_8_per_kw=7.0,
        average_irradiance=4.0,
        rent_rate=0.01,
        land_area_ratio=0.5,
        agrivoltaic_area_ratio_20=0.4,
        agrivoltaic_area_ratio_8=0.3,
        official_price_realization_ratio=0.5,
    )


def make_frame(**overrides: object) -> pd.DataFrame:
    row = {
        "PNU": "4783036037113010001",
        "COL_ADM_SE": "47830",
        "필지면적": 10_000.0,
        "배제면적": 9_000.0,
        "비배제면적": 123.0,
        "농업진흥구역면적": 5_000.0,
        "일사량": 4.0,
        "dist": np.nan,
        "공시지가": 100.0,
        "공시지가_기준연도": 2026,
    }
    row.update(overrides)
    return pd.DataFrame([row])


def parameter_workbook_row() -> dict[str, float]:
    return {
        "CapacityFactor_평균_2024": 0.1538,
        "Degradation_rate(/년)": 0.0045,
        "Discount_rate": 0.045,
        "O&M_inflation": 0.018,
        "REC(원/kWh)": 68.31,
        "REC(원/kWh)_고정가계약": 70.0,
        "REC가중치_토지": 1.0,
        "SMP(원/kWh)": 86.35,
        "SMP(원/kWh)_고정가계약": 90.0,
        "system_efficiency": 0.95,
        "모듈효율": 0.2276,
        "설치비_토지(원/kW)": 1_210_000.0,
        "설치비_영농형_20년(원/kW)": 1_258_000.0,
        "설치비_영농형_8년(원/kW)": 1_258_000.0,
        "소요면적(m2/kW)": 8.7,
        "운영비_토지(원/kW/년)": 18_300.0,
        "운영비_영농형_20년(원/kW/년)": 23_700.0,
        "운영비_영농형_8년(원/kW/년)": 23_700.0,
        "일사량평균(kWh/m2/day)": 3.78622,
        "임대요율": 0.05,
        "태양광_토지_면적비율": 0.333,
        "태양광_영농형_20년_면적비율": 0.215,
        "태양광_영농형_8년_면적비율": 0.215,
        "현실화율(공시지가/실거래가)": 0.7,
    }


def test_load_land_parameters_maps_current_workbook_columns_and_is_frozen(tmp_path):
    path = tmp_path / "parameters.xlsx"
    pd.DataFrame([parameter_workbook_row()]).to_excel(path, index=False)

    result = load_land_parameters(path)

    assert result == LandParameters(
        average_capacity_factor=0.1538,
        degradation_rate=0.0045,
        discount_rate=0.045,
        om_inflation=0.018,
        rec_price=68.31,
        fixed_contract_rec_price=70.0,
        rec_weight_land=1.0,
        smp_price=86.35,
        fixed_contract_smp_price=90.0,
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
    with pytest.raises(FrozenInstanceError):
        result.discount_rate = 0.1


def test_load_land_parameters_rejects_legacy_parameter_4_with_ambiguous_units(tmp_path):
    row = parameter_workbook_row()
    row["REC_2024(원/kWh)"] = row.pop("REC(원/kWh)")
    row["SMP_2024(원/kWh)"] = row.pop("SMP(원/kWh)")
    row["운영비_토지(원/kW/년)"] = 21.2
    path = tmp_path / "시장잠재량 Parameter_4.xlsx"
    pd.DataFrame([row]).to_excel(path, index=False)

    with pytest.raises(ValueError, match="Parameter_4.*단위"):
        load_land_parameters(path)


@pytest.mark.parametrize("bad_value", [np.nan, np.inf, "not-a-number"])
def test_load_land_parameters_rejects_non_finite_required_values(tmp_path, bad_value):
    row = parameter_workbook_row()
    row["Degradation_rate(/년)"] = bad_value
    path = tmp_path / "parameters.xlsx"
    pd.DataFrame([row]).to_excel(path, index=False)

    with pytest.raises(ValueError, match=r"Degradation_rate\(/년\)"):
        load_land_parameters(path)


@pytest.mark.parametrize(
    ("column", "bad_value"),
    [
        ("일사량평균(kWh/m2/day)", 0.0),
        ("현실화율(공시지가/실거래가)", 0.0),
        ("Discount_rate", -1.0),
        ("Degradation_rate(/년)", 1.0),
        ("모듈효율", 1.1),
    ],
)
def test_load_land_parameters_rejects_values_outside_valid_domains(
    tmp_path, column, bad_value
):
    row = parameter_workbook_row()
    row[column] = bad_value
    path = tmp_path / "parameters.xlsx"
    pd.DataFrame([row]).to_excel(path, index=False)

    with pytest.raises(ValueError, match=column.replace("(", r"\(").replace(")", r"\)")):
        load_land_parameters(path)


def test_load_land_parameters_reports_missing_required_column(tmp_path):
    row = parameter_workbook_row()
    row.pop("REC가중치_토지")
    path = tmp_path / "parameters.xlsx"
    pd.DataFrame([row]).to_excel(path, index=False)

    with pytest.raises(ValueError, match="REC가중치_토지"):
        load_land_parameters(path)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("average_irradiance", 0.0),
        ("official_price_realization_ratio", 0.0),
        ("discount_rate", -1.0),
        ("om_inflation", -1.0),
        ("degradation_rate", 1.0),
        ("module_efficiency", np.nan),
        ("installation_cost_per_kw", -1.0),
        ("agrivoltaic_installation_cost_20_per_kw", -1.0),
        ("agrivoltaic_installation_cost_8_per_kw", -1.0),
        ("annual_om_cost_per_kw", -1.0),
        ("agrivoltaic_annual_om_cost_20_per_kw", -1.0),
        ("agrivoltaic_annual_om_cost_8_per_kw", -1.0),
        ("agrivoltaic_area_ratio_20", 1.1),
        ("agrivoltaic_area_ratio_8", -0.1),
        ("rent_rate", -0.01),
    ],
)
def test_direct_land_parameters_construction_cannot_bypass_validation(
    parameters, field, bad_value
):
    with pytest.raises(ValueError):
        replace(parameters, **{field: bad_value})


def test_calculation_uses_degradation_and_direct_usable_area_without_mutating_input(parameters):
    source = make_frame()
    original = source.copy(deep=True)

    result = calculate_land_potential(source, parameters)

    pd.testing.assert_frame_equal(source, original)
    assert list(result.columns) == list(source.columns) + ADDED_COLUMNS

    row = result.iloc[0]
    capacity_factor = 0.2
    pv_factor = sum(
        (1 + parameters.om_inflation) ** year
        / (1 + parameters.discount_rate) ** (year + 1)
        for year in range(20)
    )
    annual_rent = (
        100.0
        / parameters.official_price_realization_ratio
        * parameters.required_area_m2_per_kw
        * parameters.rent_rate
    )
    discounted_generation = sum(
        capacity_factor
        * 8_760
        * 1_000
        * (1 - parameters.degradation_rate) ** year
        / (1 + parameters.discount_rate) ** (year + 1)
        for year in range(20)
    )
    legacy_discount_bug_generation = sum(
        capacity_factor
        * 8_760
        * 1_000
        * (1 - parameters.discount_rate) ** year
        / (1 + parameters.discount_rate) ** (year + 1)
        for year in range(20)
    )
    expected_lcoe = (
        parameters.installation_cost_per_kw
        + annual_rent * pv_factor
        + parameters.annual_om_cost_per_kw * pv_factor
    ) * 1_000 / discounted_generation
    expected_generation = (
        4.0
        * 365
        * 123.0
        / 1e9
        * parameters.module_efficiency
        * parameters.system_efficiency
        * parameters.land_area_ratio
    )
    expected_capacity = expected_generation / (365 * 24 * capacity_factor) * 1_000

    assert row["CapacityFactor"] == pytest.approx(capacity_factor)
    assert row["임대료_기준가(원/kW/년)"] == pytest.approx(annual_rent)
    assert row["토지임대료_20년(원/kW)"] == pytest.approx(annual_rent * pv_factor)
    assert row["운영비_토지_20년(원/kW)"] == pytest.approx(
        parameters.annual_om_cost_per_kw * pv_factor
    )
    assert row["발전량_토지_20년(Wh/kW)"] == pytest.approx(discounted_generation)
    assert row["발전량_토지_20년(Wh/kW)"] != pytest.approx(
        legacy_discount_bug_generation
    )
    assert row["LCOE_토지(원/kWh)"] == pytest.approx(expected_lcoe)
    assert row["경제성임계값_토지(원/kWh)"] == pytest.approx(2_000.0)
    assert bool(row["경제성통과"])
    assert row["시장잠재량_토지_발전량(TWh/년)"] == pytest.approx(expected_generation)
    assert row["시장잠재량_토지_설비용량(GW)"] == pytest.approx(expected_capacity)
    assert not bool(row["누락_일사량"])
    assert not bool(row["누락_공시지가"])
    assert bool(row["누락_dist"])


def test_missing_or_invalid_economic_inputs_block_lcoe_and_potential(parameters):
    rows = pd.concat(
        [
            make_frame(PNU="missing-sun", 일사량=np.nan),
            make_frame(PNU="zero-sun", 일사량=0.0),
            make_frame(PNU="missing-price", 공시지가=np.nan),
            make_frame(PNU="negative-price", 공시지가=-1.0),
        ],
        ignore_index=True,
    )

    result = calculate_land_potential(rows, parameters)

    assert result["LCOE_토지(원/kWh)"].isna().all()
    assert (result["시장잠재량_토지_발전량(TWh/년)"] == 0).all()
    assert (result["시장잠재량_토지_설비용량(GW)"] == 0).all()
    assert (~result["경제성통과"]).all()
    assert result.loc[:1, "누락_일사량"].all()
    assert result.loc[2:, "누락_공시지가"].all()


def test_negative_usable_area_is_clamped_to_zero_without_blocking_economics(parameters):
    source = make_frame(비배제면적=-10.0, dist=500.0, 공시지가=0.0)

    result = calculate_land_potential(source, parameters)
    row = result.iloc[0]

    assert bool(row["경제성통과"])
    assert row["시장잠재량_토지_발전량(TWh/년)"] == 0
    assert row["시장잠재량_토지_설비용량(GW)"] == 0
    assert not bool(row["누락_공시지가"])
    assert not bool(row["누락_dist"])


@pytest.mark.parametrize("bad_area", [np.nan, np.inf, -np.inf])
def test_non_finite_usable_area_is_zeroed(parameters, bad_area):
    result = calculate_land_potential(make_frame(비배제면적=bad_area), parameters)

    assert result.loc[0, "시장잠재량_토지_발전량(TWh/년)"] == 0
    assert result.loc[0, "시장잠재량_토지_설비용량(GW)"] == 0
    assert np.isfinite(result.loc[0, "LCOE_토지(원/kWh)"])


def test_failed_economic_threshold_zeroes_market_potential(parameters):
    uneconomic_parameters = replace(parameters, smp_price=0.0, rec_price=0.0)

    result = calculate_land_potential(make_frame(), uneconomic_parameters)

    assert not bool(result.loc[0, "경제성통과"])
    assert result.loc[0, "LCOE_토지(원/kWh)"] > 0
    assert result.loc[0, "시장잠재량_토지_발전량(TWh/년)"] == 0
    assert result.loc[0, "시장잠재량_토지_설비용량(GW)"] == 0


def test_calculation_reports_missing_required_input_columns(parameters):
    source = make_frame().drop(
        columns=["비배제면적", "농업진흥구역면적", "공시지가"]
    )

    with pytest.raises(
        ValueError,
        match="비배제면적.*농업진흥구역면적.*공시지가",
    ):
        calculate_land_potential(source, parameters)


def test_calculation_adds_period_specific_agrivoltaic_potential(parameters):
    result = calculate_land_potential(make_frame(), parameters)
    row = result.iloc[0]

    overlap_ratio = 0.5
    agrivoltaic_usable_area = 123.0 * overlap_ratio
    capacity_factor = 0.2

    def present_value_factor(years: int) -> float:
        return sum(
            (1 + parameters.om_inflation) ** year
            / (1 + parameters.discount_rate) ** (year + 1)
            for year in range(years)
        )

    def discounted_generation(years: int) -> float:
        return sum(
            capacity_factor
            * 8_760
            * 1_000
            * (1 - parameters.degradation_rate) ** year
            / (1 + parameters.discount_rate) ** (year + 1)
            for year in range(years)
        )

    annual_rent = (
        100.0
        / parameters.official_price_realization_ratio
        * parameters.required_area_m2_per_kw
        * parameters.rent_rate
    )
    expected_lcoe_8 = (
        parameters.agrivoltaic_installation_cost_8_per_kw
        + (
            annual_rent
            + parameters.agrivoltaic_annual_om_cost_8_per_kw
        )
        * present_value_factor(8)
    ) * 1_000 / discounted_generation(8)
    expected_lcoe_20 = (
        parameters.agrivoltaic_installation_cost_20_per_kw
        + (
            annual_rent
            + parameters.agrivoltaic_annual_om_cost_20_per_kw
        )
        * present_value_factor(20)
    ) * 1_000 / discounted_generation(20)
    expected_lcoe_23 = (
        parameters.agrivoltaic_installation_cost_20_per_kw
        + (
            annual_rent
            + parameters.agrivoltaic_annual_om_cost_20_per_kw
        )
        * present_value_factor(23)
    ) * 1_000 / discounted_generation(23)

    expected_generation_8 = (
        4.0
        * 365
        * agrivoltaic_usable_area
        / 1e9
        * parameters.module_efficiency
        * parameters.system_efficiency
        * parameters.agrivoltaic_area_ratio_8
    )
    expected_generation_20 = (
        4.0
        * 365
        * agrivoltaic_usable_area
        / 1e9
        * parameters.module_efficiency
        * parameters.system_efficiency
        * parameters.agrivoltaic_area_ratio_20
    )
    expected_capacity_8 = (
        expected_generation_8
        / (365 * 24 * capacity_factor)
        * 1_000
    )
    expected_capacity_20 = (
        expected_generation_20
        / (365 * 24 * capacity_factor)
        * 1_000
    )

    assert row["농업진흥구역_겹침비율"] == pytest.approx(overlap_ratio)
    assert row["영농형_비배제면적"] == pytest.approx(
        agrivoltaic_usable_area
    )
    assert row["LCOE_영농형_8년(원/kWh)"] == pytest.approx(expected_lcoe_8)
    assert row["LCOE_영농형_20년(원/kWh)"] == pytest.approx(
        expected_lcoe_20
    )
    assert row["LCOE_영농형_23년(원/kWh)"] == pytest.approx(
        expected_lcoe_23
    )
    assert row["시장잠재량_영농형_8년_발전량(TWh/년)"] == pytest.approx(
        expected_generation_8
    )
    assert row["시장잠재량_영농형_8년_설비용량(GW)"] == pytest.approx(
        expected_capacity_8
    )
    assert row["시장잠재량_영농형_20년_발전량(TWh/년)"] == pytest.approx(
        expected_generation_20
    )
    assert row["시장잠재량_영농형_20년_설비용량(GW)"] == pytest.approx(
        expected_capacity_20
    )
    assert row["시장잠재량_영농형_23년_발전량(TWh/년)"] == pytest.approx(
        expected_generation_20
    )
    assert row[
        "시장잠재량_영농형_20년_발전량(TWh/년)_고정가계약"
    ] == pytest.approx(expected_generation_20)
    assert row[
        "시장잠재량_영농형_8년_발전량(TWh/년)_고정가계약"
    ] == pytest.approx(expected_generation_8)
    assert row[
        "시장잠재량_영농형_23년_발전량(TWh/년)_고정가계약"
    ] == pytest.approx(expected_generation_20)
    assert bool(row["경제성통과_영농형_8년"])
    assert bool(row["경제성통과_영농형_8년_고정가계약"])
    assert bool(row["경제성통과_영농형_20년"])
    assert bool(row["경제성통과_영농형_20년_고정가계약"])
    assert bool(row["경제성통과_영농형_23년"])
    assert bool(row["경제성통과_영농형_23년_고정가계약"])


def test_fixed_contract_threshold_is_independent_from_regular_contract(
    parameters,
):
    fixed_only = replace(parameters, smp_price=0.0, rec_price=0.0)

    row = calculate_land_potential(make_frame(), fixed_only).iloc[0]

    assert row["시장잠재량_영농형_20년_발전량(TWh/년)"] == 0
    for years in (8, 20, 23):
        assert row[
            f"시장잠재량_영농형_{years}년_발전량(TWh/년)_고정가계약"
        ] > 0
        assert not bool(row[f"경제성통과_영농형_{years}년"])
        assert bool(row[f"경제성통과_영농형_{years}년_고정가계약"])


def test_zero_agriculture_overlap_zeroes_only_agrivoltaic_potential(
    parameters,
):
    row = calculate_land_potential(
        make_frame(농업진흥구역면적=0.0),
        parameters,
    ).iloc[0]

    agrivoltaic_market_columns = [
        column
        for column in ADDED_COLUMNS
        if column.startswith("시장잠재량_영농형")
    ]
    assert (row[agrivoltaic_market_columns] == 0).all()
    assert row["시장잠재량_토지_발전량(TWh/년)"] > 0


def test_verified_live_parcel_regression_values():
    parameters = LandParameters(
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
    source = make_frame(
        필지면적=8541.996519108967,
        배제면적=8541.979495355416,
        비배제면적=0.01702375355125696,
        일사량=3.797933039,
        dist=40.3501174050533,
        공시지가=1960.0,
        공시지가_기준연도=2026,
    )

    row = calculate_land_potential(source, parameters).iloc[0]

    assert row["CapacityFactor"] == pytest.approx(0.15427579522536988)
    assert row["LCOE_토지(원/kWh)"] == pytest.approx(88.72736947671567)
    assert row["경제성임계값_토지(원/kWh)"] == pytest.approx(154.66)
    assert bool(row["경제성통과"])
    assert row["시장잠재량_토지_발전량(TWh/년)"] == pytest.approx(
        1.6991651337292334e-09
    )
    assert row["시장잠재량_토지_설비용량(GW)"] == pytest.approx(
        1.2572848662907631e-09
    )
