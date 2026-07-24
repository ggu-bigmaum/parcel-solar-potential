# `.env` Automatic Loading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load local PostgreSQL settings from an ignored project-root `.env` file without overriding process environment variables.

**Architecture:** `DatabaseConfig.from_env()` calls `python-dotenv` only when no explicit mapping is supplied. The loader uses the `.env` beside `parcel_land_runner.py` with `override=False`, preserving explicit runtime configuration.

**Tech Stack:** Python 3.11–3.12, python-dotenv, pytest

---

### Task 1: Specify `.env` precedence

**Files:**
- Modify: `tests/test_parcel_land_runner.py`

- [ ] Add a test that writes a temporary `.env`, redirects `_ENV_FILE`, and verifies `DatabaseConfig.from_env()` reads it.
- [ ] Add a test proving an existing `PGHOST` value wins over the file value.
- [ ] Run the two tests and confirm they fail because `.env` is not loaded.

### Task 2: Implement automatic loading

**Files:**
- Modify: `parcel_land_runner.py`
- Modify: `requirements.txt`

- [ ] Add the verified `python-dotenv` version to requirements.
- [ ] Load `_ENV_FILE` with `override=False` only when `env is None`.
- [ ] Run the focused tests and confirm they pass.
- [ ] Run the complete test suite.

### Task 3: Create local configuration safely

**Files:**
- Create locally only: `.env`

- [ ] Create `.env` with the current local PostgreSQL settings.
- [ ] Verify `git check-ignore .env` succeeds.
- [ ] Verify `.env` is absent from `git status` and the committed tree.

