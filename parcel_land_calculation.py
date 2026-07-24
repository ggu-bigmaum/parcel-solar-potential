"""필지 단위 토지형·영농형 태양광 경제성 및 시장잠재량 계산."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class LandParameters:
    average_capacity_factor: float
    degradation_rate: float
    discount_rate: float
    om_inflation: float
    rec_price: float
    fixed_contract_rec_price: float
    rec_weight_land: float
    smp_price: float
    fixed_contract_smp_price: float
    system_efficiency: float
    module_efficiency: float
    installation_cost_per_kw: float
    agrivoltaic_installation_cost_20_per_kw: float
    agrivoltaic_installation_cost_8_per_kw: float
    required_area_m2_per_kw: float
    annual_om_cost_per_kw: float
    agrivoltaic_annual_om_cost_20_per_kw: float
    agrivoltaic_annual_om_cost_8_per_kw: float
    average_irradiance: float
    rent_rate: float
    land_area_ratio: float
    agrivoltaic_area_ratio_20: float
    agrivoltaic_area_ratio_8: float
    official_price_realization_ratio: float

    def __post_init__(self) -> None:
        """직접 생성해도 로더와 동일한 숫자·범위 검증을 적용한다."""
        values: dict[str, float] = {}
        invalid_fields: list[str] = []
        for field_name in self.__dataclass_fields__:
            try:
                value = float(getattr(self, field_name))
            except (TypeError, ValueError):
                invalid_fields.append(field_name)
                continue
            if not np.isfinite(value):
                invalid_fields.append(field_name)
                continue
            values[field_name] = value
            object.__setattr__(self, field_name, value)

        if invalid_fields:
            columns = sorted({_PARAMETER_COLUMNS[field] for field in invalid_fields})
            raise ValueError(f"파라미터 값이 유효하지 않습니다: {', '.join(columns)}")
        _validate_parameter_domains(values)


_PARAMETER_COLUMNS = {
    "average_capacity_factor": "CapacityFactor_평균_2024",
    "degradation_rate": "Degradation_rate(/년)",
    "discount_rate": "Discount_rate",
    "om_inflation": "O&M_inflation",
    "rec_price": "REC(원/kWh)",
    "fixed_contract_rec_price": "REC(원/kWh)_고정가계약",
    "rec_weight_land": "REC가중치_토지",
    "smp_price": "SMP(원/kWh)",
    "fixed_contract_smp_price": "SMP(원/kWh)_고정가계약",
    "system_efficiency": "system_efficiency",
    "module_efficiency": "모듈효율",
    "installation_cost_per_kw": "설치비_토지(원/kW)",
    "agrivoltaic_installation_cost_20_per_kw":
        "설치비_영농형_20년(원/kW)",
    "agrivoltaic_installation_cost_8_per_kw":
        "설치비_영농형_8년(원/kW)",
    "required_area_m2_per_kw": "소요면적(m2/kW)",
    "annual_om_cost_per_kw": "운영비_토지(원/kW/년)",
    "agrivoltaic_annual_om_cost_20_per_kw":
        "운영비_영농형_20년(원/kW/년)",
    "agrivoltaic_annual_om_cost_8_per_kw":
        "운영비_영농형_8년(원/kW/년)",
    "average_irradiance": "일사량평균(kWh/m2/day)",
    "rent_rate": "임대요율",
    "land_area_ratio": "태양광_토지_면적비율",
    "agrivoltaic_area_ratio_20": "태양광_영농형_20년_면적비율",
    "agrivoltaic_area_ratio_8": "태양광_영농형_8년_면적비율",
    "official_price_realization_ratio": "현실화율(공시지가/실거래가)",
}

def _validate_parameter_domains(values: dict[str, float]) -> None:
    """계산식의 분모와 물리적 비율에 허용되지 않는 값을 차단한다."""
    invalid_fields: list[str] = []

    positive_fields = (
        "average_capacity_factor",
        "system_efficiency",
        "module_efficiency",
        "required_area_m2_per_kw",
        "average_irradiance",
        "official_price_realization_ratio",
    )
    invalid_fields.extend(field for field in positive_fields if values[field] <= 0)

    unit_interval_fields = (
        "average_capacity_factor",
        "system_efficiency",
        "module_efficiency",
        "land_area_ratio",
        "agrivoltaic_area_ratio_20",
        "agrivoltaic_area_ratio_8",
    )
    invalid_fields.extend(
        field for field in unit_interval_fields if not 0 <= values[field] <= 1
    )

    if not 0 <= values["degradation_rate"] < 1:
        invalid_fields.append("degradation_rate")
    if values["discount_rate"] <= -1:
        invalid_fields.append("discount_rate")
    if values["om_inflation"] <= -1:
        invalid_fields.append("om_inflation")

    nonnegative_fields = (
        "rec_price",
        "fixed_contract_rec_price",
        "rec_weight_land",
        "smp_price",
        "fixed_contract_smp_price",
        "installation_cost_per_kw",
        "agrivoltaic_installation_cost_20_per_kw",
        "agrivoltaic_installation_cost_8_per_kw",
        "annual_om_cost_per_kw",
        "agrivoltaic_annual_om_cost_20_per_kw",
        "agrivoltaic_annual_om_cost_8_per_kw",
        "rent_rate",
        "land_area_ratio",
        "agrivoltaic_area_ratio_20",
        "agrivoltaic_area_ratio_8",
    )
    invalid_fields.extend(field for field in nonnegative_fields if values[field] < 0)

    if invalid_fields:
        columns = sorted({_PARAMETER_COLUMNS[field] for field in invalid_fields})
        raise ValueError(f"파라미터 값의 허용 범위를 벗어났습니다: {', '.join(columns)}")

_REQUIRED_INPUT_COLUMNS = [
    "PNU",
    "COL_ADM_SE",
    "필지면적",
    "배제면적",
    "비배제면적",
    "농업진흥구역면적",
    "일사량",
    "dist",
    "공시지가",
    "공시지가_기준연도",
]


def load_land_parameters(path: str | Path) -> LandParameters:
    """기존 파라미터 엑셀의 첫 행에서 토지형 계산값을 읽는다."""
    parameter_frame = pd.read_excel(path)
    if parameter_frame.empty:
        raise ValueError("파라미터 파일에 데이터 행이 없습니다.")

    legacy_columns = {"REC_2024(원/kWh)", "SMP_2024(원/kWh)"}
    if legacy_columns.intersection(parameter_frame.columns):
        raise ValueError(
            "Parameter_4.xlsx는 운영비 단위가 현재 계산 파라미터와 달라 "
            "안전하게 지원할 수 없습니다. "
            "시장잠재량 Parameter_20250205_2025기준_S1.xlsx를 사용하세요."
        )

    missing_columns = [
        column
        for column in _PARAMETER_COLUMNS.values()
        if column not in parameter_frame.columns
    ]
    if missing_columns:
        raise ValueError(f"필수 파라미터 컬럼이 없습니다: {', '.join(missing_columns)}")

    first_row = parameter_frame.iloc[0]
    values: dict[str, float] = {}
    for field_name, column_name in _PARAMETER_COLUMNS.items():
        value = pd.to_numeric(first_row[column_name], errors="coerce")
        if not np.isfinite(value):
            raise ValueError(f"파라미터 값이 유효하지 않습니다: {column_name}")
        values[field_name] = float(value)

    return LandParameters(**values)


def calculate_land_potential(
    frame: pd.DataFrame,
    parameters: LandParameters,
) -> pd.DataFrame:
    """입력 필지를 변경하지 않고 토지형·영농형 시장잠재량을 계산한다."""
    missing_columns = [column for column in _REQUIRED_INPUT_COLUMNS if column not in frame.columns]
    if missing_columns:
        raise ValueError(f"필수 입력 컬럼이 없습니다: {', '.join(missing_columns)}")

    result = frame.copy(deep=True)
    irradiance = pd.to_numeric(result["일사량"], errors="coerce").astype(float)
    official_price = pd.to_numeric(result["공시지가"], errors="coerce").astype(float)
    distance = pd.to_numeric(result["dist"], errors="coerce").astype(float)
    raw_usable_area = pd.to_numeric(result["비배제면적"], errors="coerce").astype(float)
    usable_area = raw_usable_area.where(
        np.isfinite(raw_usable_area) & raw_usable_area.gt(0),
        0.0,
    )
    parcel_area = pd.to_numeric(
        result["필지면적"],
        errors="coerce",
    ).astype(float)
    raw_agriculture_area = pd.to_numeric(
        result["농업진흥구역면적"],
        errors="coerce",
    ).astype(float)
    valid_parcel_area = np.isfinite(parcel_area) & parcel_area.gt(0)
    agriculture_area = raw_agriculture_area.where(
        np.isfinite(raw_agriculture_area) & raw_agriculture_area.gt(0),
        0.0,
    )
    agriculture_area = agriculture_area.clip(lower=0.0).where(
        ~valid_parcel_area,
        agriculture_area.clip(upper=parcel_area),
    )
    agriculture_overlap_ratio = pd.Series(
        0.0,
        index=result.index,
        dtype=float,
    )
    agriculture_overlap_ratio.loc[valid_parcel_area] = (
        agriculture_area.loc[valid_parcel_area]
        / parcel_area.loc[valid_parcel_area]
    ).clip(lower=0.0, upper=1.0)
    agrivoltaic_usable_area = (
        usable_area * agriculture_overlap_ratio
    )

    missing_irradiance = ~np.isfinite(irradiance) | (irradiance <= 0)
    missing_official_price = ~np.isfinite(official_price) | (official_price < 0)
    missing_distance = ~np.isfinite(distance)

    capacity_factor = (
        irradiance
        / parameters.average_irradiance
        * parameters.average_capacity_factor
    ).mask(missing_irradiance)

    present_value_factor = sum(
        (1 + parameters.om_inflation) ** year
        / (1 + parameters.discount_rate) ** (year + 1)
        for year in range(20)
    )
    annual_rent = (
        official_price
        / parameters.official_price_realization_ratio
        * parameters.required_area_m2_per_kw
        * parameters.rent_rate
    ).mask(missing_official_price)
    rent_present_value = annual_rent * present_value_factor
    om_present_value = parameters.annual_om_cost_per_kw * present_value_factor

    generation_factor = sum(
        8_760
        * 1_000
        * (1 - parameters.degradation_rate) ** year
        / (1 + parameters.discount_rate) ** (year + 1)
        for year in range(20)
    )
    discounted_generation = capacity_factor * generation_factor

    valid_economics = (
        ~missing_irradiance
        & ~missing_official_price
        & np.isfinite(discounted_generation)
        & (discounted_generation > 0)
    )
    lcoe = pd.Series(np.nan, index=result.index, dtype=float)
    lcoe.loc[valid_economics] = (
        parameters.installation_cost_per_kw
        + rent_present_value.loc[valid_economics]
        + om_present_value
    ) * 1_000 / discounted_generation.loc[valid_economics]

    economic_threshold = parameters.smp_price + (
        parameters.rec_price * parameters.rec_weight_land
    )
    economics_passed = valid_economics & lcoe.le(economic_threshold)

    annual_market_generation = (
        irradiance
        * 365
        * usable_area
        / 1e9
        * parameters.module_efficiency
        * parameters.system_efficiency
        * parameters.land_area_ratio
    ).where(economics_passed, 0.0)
    market_capacity = pd.Series(0.0, index=result.index, dtype=float)
    market_capacity.loc[economics_passed] = (
        annual_market_generation.loc[economics_passed]
        / (365 * 24 * capacity_factor.loc[economics_passed])
        * 1_000
    )

    result["CapacityFactor"] = capacity_factor
    result["임대료_기준가(원/kW/년)"] = annual_rent
    result["토지임대료_20년(원/kW)"] = rent_present_value
    result["운영비_토지_20년(원/kW)"] = om_present_value
    result["발전량_토지_20년(Wh/kW)"] = discounted_generation
    result["LCOE_토지(원/kWh)"] = lcoe
    result["경제성임계값_토지(원/kWh)"] = economic_threshold
    result["시장잠재량_토지_발전량(TWh/년)"] = annual_market_generation
    result["시장잠재량_토지_설비용량(GW)"] = market_capacity
    result["경제성통과"] = economics_passed
    result["누락_일사량"] = missing_irradiance
    result["누락_공시지가"] = missing_official_price
    result["누락_dist"] = missing_distance

    def period_metrics(
        *,
        years: int,
        installation_cost_per_kw: float,
        annual_om_cost_per_kw: float,
        area_ratio: float,
        threshold: float,
    ) -> dict[str, pd.Series | float]:
        period_present_value_factor = sum(
            (1 + parameters.om_inflation) ** year
            / (1 + parameters.discount_rate) ** (year + 1)
            for year in range(years)
        )
        rent_present_value_period = (
            annual_rent * period_present_value_factor
        )
        om_present_value_period = (
            annual_om_cost_per_kw * period_present_value_factor
        )
        generation_factor_period = sum(
            8_760
            * 1_000
            * (1 - parameters.degradation_rate) ** year
            / (1 + parameters.discount_rate) ** (year + 1)
            for year in range(years)
        )
        discounted_generation_period = (
            capacity_factor * generation_factor_period
        )
        valid_period = (
            valid_economics
            & np.isfinite(discounted_generation_period)
            & discounted_generation_period.gt(0)
        )
        lcoe_period = pd.Series(
            np.nan,
            index=result.index,
            dtype=float,
        )
        lcoe_period.loc[valid_period] = (
            installation_cost_per_kw
            + rent_present_value_period.loc[valid_period]
            + om_present_value_period
        ) * 1_000 / discounted_generation_period.loc[valid_period]
        passed_period = valid_period & lcoe_period.le(threshold)
        annual_generation_period = (
            irradiance
            * 365
            * agrivoltaic_usable_area
            / 1e9
            * parameters.module_efficiency
            * parameters.system_efficiency
            * area_ratio
        ).where(passed_period, 0.0)
        capacity_period = pd.Series(
            0.0,
            index=result.index,
            dtype=float,
        )
        capacity_period.loc[passed_period] = (
            annual_generation_period.loc[passed_period]
            / (
                365
                * 24
                * capacity_factor.loc[passed_period]
            )
            * 1_000
        )
        return {
            "rent_present_value": rent_present_value_period,
            "om_present_value": om_present_value_period,
            "discounted_generation": discounted_generation_period,
            "lcoe": lcoe_period,
            "passed": passed_period,
            "annual_generation": annual_generation_period,
            "capacity": capacity_period,
        }

    regular_threshold = parameters.smp_price + (
        parameters.rec_price * parameters.rec_weight_land
    )
    fixed_contract_threshold = parameters.fixed_contract_smp_price + (
        parameters.fixed_contract_rec_price
        * parameters.rec_weight_land
    )
    agrivoltaic_8 = period_metrics(
        years=8,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_8_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_8_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_8,
        threshold=regular_threshold,
    )
    agrivoltaic_20 = period_metrics(
        years=20,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_20_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_20_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_20,
        threshold=regular_threshold,
    )
    agrivoltaic_8_fixed = period_metrics(
        years=8,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_8_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_8_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_8,
        threshold=fixed_contract_threshold,
    )
    agrivoltaic_20_fixed = period_metrics(
        years=20,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_20_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_20_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_20,
        threshold=fixed_contract_threshold,
    )
    agrivoltaic_23 = period_metrics(
        years=23,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_20_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_20_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_20,
        threshold=regular_threshold,
    )
    agrivoltaic_23_fixed = period_metrics(
        years=23,
        installation_cost_per_kw=(
            parameters.agrivoltaic_installation_cost_20_per_kw
        ),
        annual_om_cost_per_kw=(
            parameters.agrivoltaic_annual_om_cost_20_per_kw
        ),
        area_ratio=parameters.agrivoltaic_area_ratio_20,
        threshold=fixed_contract_threshold,
    )

    result["농업진흥구역_겹침비율"] = agriculture_overlap_ratio
    result["영농형_비배제면적"] = agrivoltaic_usable_area
    result["토지임대료_8년(원/kW)"] = agrivoltaic_8[
        "rent_present_value"
    ]
    result["토지임대료_23년(원/kW)"] = agrivoltaic_23[
        "rent_present_value"
    ]
    result["운영비_영농형_8년(원/kW)"] = agrivoltaic_8[
        "om_present_value"
    ]
    result["운영비_영농형_20년(원/kW)"] = agrivoltaic_20[
        "om_present_value"
    ]
    result["운영비_영농형_23년(원/kW)"] = agrivoltaic_23[
        "om_present_value"
    ]
    result["발전량_영농형_8년(Wh/kW)"] = agrivoltaic_8[
        "discounted_generation"
    ]
    result["발전량_영농형_20년(Wh/kW)"] = agrivoltaic_20[
        "discounted_generation"
    ]
    result["발전량_영농형_23년(Wh/kW)"] = agrivoltaic_23[
        "discounted_generation"
    ]
    result["LCOE_영농형_8년(원/kWh)"] = agrivoltaic_8["lcoe"]
    result["LCOE_영농형_20년(원/kWh)"] = agrivoltaic_20["lcoe"]
    result["LCOE_영농형_23년(원/kWh)"] = agrivoltaic_23["lcoe"]
    result["경제성임계값_영농형(원/kWh)"] = regular_threshold
    result[
        "경제성임계값_영농형_8년_고정가계약(원/kWh)"
    ] = fixed_contract_threshold
    result[
        "경제성임계값_영농형_20년_고정가계약(원/kWh)"
    ] = fixed_contract_threshold
    result[
        "경제성임계값_영농형_23년_고정가계약(원/kWh)"
    ] = fixed_contract_threshold
    result[
        "시장잠재량_영농형_8년_발전량(TWh/년)"
    ] = agrivoltaic_8["annual_generation"]
    result[
        "시장잠재량_영농형_8년_설비용량(GW)"
    ] = agrivoltaic_8["capacity"]
    result[
        "시장잠재량_영농형_8년_발전량(TWh/년)_고정가계약"
    ] = agrivoltaic_8_fixed["annual_generation"]
    result[
        "시장잠재량_영농형_8년_설비용량(GW)_고정가계약"
    ] = agrivoltaic_8_fixed["capacity"]
    result[
        "시장잠재량_영농형_20년_발전량(TWh/년)"
    ] = agrivoltaic_20["annual_generation"]
    result[
        "시장잠재량_영농형_20년_설비용량(GW)"
    ] = agrivoltaic_20["capacity"]
    result[
        "시장잠재량_영농형_20년_발전량(TWh/년)_고정가계약"
    ] = agrivoltaic_20_fixed["annual_generation"]
    result[
        "시장잠재량_영농형_20년_설비용량(GW)_고정가계약"
    ] = agrivoltaic_20_fixed["capacity"]
    result[
        "시장잠재량_영농형_23년_발전량(TWh/년)"
    ] = agrivoltaic_23["annual_generation"]
    result[
        "시장잠재량_영농형_23년_설비용량(GW)"
    ] = agrivoltaic_23["capacity"]
    result[
        "시장잠재량_영농형_23년_발전량(TWh/년)_고정가계약"
    ] = agrivoltaic_23_fixed["annual_generation"]
    result[
        "시장잠재량_영농형_23년_설비용량(GW)_고정가계약"
    ] = agrivoltaic_23_fixed["capacity"]
    result["경제성통과_영농형_8년"] = agrivoltaic_8["passed"]
    result[
        "경제성통과_영농형_8년_고정가계약"
    ] = agrivoltaic_8_fixed["passed"]
    result["경제성통과_영농형_20년"] = agrivoltaic_20["passed"]
    result[
        "경제성통과_영농형_20년_고정가계약"
    ] = agrivoltaic_20_fixed["passed"]
    result["경제성통과_영농형_23년"] = agrivoltaic_23["passed"]
    result[
        "경제성통과_영농형_23년_고정가계약"
    ] = agrivoltaic_23_fixed["passed"]

    return result
