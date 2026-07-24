# Parcel Agrivoltaic Potential Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Calculate parcel-level agrivoltaic potential for 8, 20, and 23 years plus each period's fixed-price contract and include it in nationwide reporting.

**Architecture:** Precompute the scenario-independent parcel/agriculture overlap once in `연속지적도_영농형면적`, then use an indexed PNU join in every read-only scenario run. Keep all economic calculations in the pure Pandas calculation module and reuse the generic nationwide reporter.

**Tech Stack:** Python 3, Pandas, NumPy, PyArrow, SQLAlchemy, PostgreSQL 15, PostGIS, pytest

---

### Task 1: Load and validate agrivoltaic parameters

**Files:**
- Modify: `parcel_land_calculation.py`
- Test: `tests/test_parcel_land_calculation.py`

- [x] Add failing tests for the agrivoltaic installation cost, O&M cost, area ratio, and fixed-price SMP/REC workbook columns.
- [x] Run `python -m pytest tests/test_parcel_land_calculation.py -q -p no:cacheprovider` and confirm the new tests fail because the fields are absent.
- [x] Extend `LandParameters` and `_PARAMETER_COLUMNS` with the eight-year, twenty-year, and fixed-price fields; validate costs as nonnegative and ratios as 0~1.
- [x] Re-run the calculation tests and confirm they pass.

### Task 2: Add precomputed agricultural overlap to the regional input query

**Files:**
- Modify: `parcel_land_runner.py`
- Test: `tests/test_parcel_land_runner.py`

- [x] Add failing query tests requiring `연속지적도_영농형면적`, a PNU join, and no geometry or PostGIS function in the runtime query.
- [x] Add failing source validation tests for negative, nonfinite, and over-parcel agricultural overlap area.
- [x] Run the runner tests and confirm the new tests fail.
- [x] Add the agriculture-area table to `TableConfig`, CLI arguments, and identifier validation.
- [x] Join the precomputed table by PNU and convert absent rows to zero overlap.
- [x] Validate `농업진흥구역면적` against `필지면적`.
- [x] Re-run the runner tests and confirm they pass.

### Task 3: Calculate 8/20/23-year agrivoltaic potential

**Files:**
- Modify: `parcel_land_calculation.py`
- Test: `tests/test_parcel_land_calculation.py`

- [x] Add failing tests for overlap ratio, agrivoltaic usable area, period-specific LCOE, ordinary contract output, and the 20-year fixed-price output.
- [x] Add failing tests proving zero overlap produces zero potential and does not alter land potential.
- [x] Run the calculation tests and confirm the new tests fail.
- [x] Implement reusable present-value and period calculation helpers.
- [x] Calculate the eight output market-potential columns and diagnostic columns from the approved area formula.
- [x] Re-run the calculation tests and confirm they pass.

### Task 4: Include agrivoltaic metrics in progress and nationwide reporting

**Files:**
- Modify: `parcel_land_runner.py`
- Modify: `parcel_land_reporting.py`
- Test: `tests/test_parcel_land_runner.py`
- Test: `tests/test_parcel_land_reporting.py`

- [x] Add failing tests requiring region summaries to expose each agrivoltaic metric pair and output filenames to describe combined parcel results.
- [x] Run the reporting and runner tests and confirm the new tests fail.
- [x] Extend `RegionRunResult` diagnostics and rename combined output files without adding a summary CSV.
- [x] Re-run the reporting and runner tests and confirm they pass.

### Task 5: Verify with live PostgreSQL input and artifacts

**Files:**
- Create: `sql/agrivoltaic_area_preprocess.sql`
- Verify: `sql/required_indexes.sql`
- Verify: `2. Output/`
- Verify: `3. Image/`

- [x] Finish and validate the source/geometry indexes and run the one-time overlap preprocessing SQL.
- [x] Confirm the precomputed table has a unique PNU index, positive finite areas, and no area above its parcel.
- [x] Run one `COL_ADM_SE` and compare row counts, area balance, finite outputs, and period ordering.
- [x] Run nationwide with default output settings and capture the printed land and agrivoltaic summary.
- [x] Enable detail CSV and image settings, rerun nationwide, and verify the CSV header/row count/metric totals and PNG signature/dimensions.
- [x] Restore default output settings to disabled.
- [x] Run the complete test suite, in-memory compile check, `git diff --check`, and inspect `git status`.
- [x] Prepare the reviewed, secret-free source set for the initial commit.
