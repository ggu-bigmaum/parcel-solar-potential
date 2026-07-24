# Parcel Solar Potential

대한민국 필지 단위의 토지형·영농형 태양광 시장잠재량을 계산하는
PostgreSQL/PostGIS 기반 Python 프로젝트입니다.

## 주요 기능

- 필지의 배제면적과 비배제면적을 그대로 사용한 토지형 시장잠재량 계산
- 농업진흥구역 겹침비율을 반영한 영농형 8년·20년·23년 계산
- 영농형 8년·20년·23년 고정가계약 결과 계산
- `COL_ADM_SE` 단위 진행상태와 전국 합계 출력
- 선택적 전국 상세 CSV 및 서머리 PNG 생성
- 계산 결과를 DB에 쓰지 않는 읽기 전용 실행 구조

## 보안 원칙

- DB 비밀번호와 접속 문자열을 코드에 저장하지 않습니다.
- 비밀번호는 실행 프로세스의 `PGPASSWORD` 환경변수로만 전달합니다.
- `.env`, 원본 데이터, 파라미터 Excel, CSV 및 이미지 결과는 Git에서 제외합니다.
- `.env.example`에는 실제 비밀번호를 입력하거나 커밋하지 않습니다.

## 요구 환경

- Python 3.11~3.12
- PostgreSQL 15 이상
- PostGIS
- 입력 테이블의 좌표계: EPSG:32652

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## DB 연결 설정

실행용 DB 계정은 대상 테이블에 `SELECT` 권한만 가진 전용 계정을
권장합니다. PowerShell에서는 자격증명 창에서 비밀번호를 마스킹해
입력합니다.

프로젝트 루트의 `.env`는 실행 시 자동으로 읽으며 Git에는 올라가지
않습니다. `.env.example`을 복사한 뒤 로컬 접속정보를 입력할 수 있습니다.

```powershell
Copy-Item .env.example .env
```

이미 PowerShell 환경변수에 같은 키가 있으면 환경변수 값이 `.env`보다
우선합니다.

```powershell
$dbCredential = Get-Credential -UserName "parcel_solar_reader"
$env:PGHOST = "localhost"
$env:PGPORT = "5432"
$env:PGDATABASE = "Test"
$env:PGUSER = $dbCredential.UserName
$env:PGPASSWORD = $dbCredential.GetNetworkCredential().Password
```

Python 연결도 `default_transaction_read_only=on`을 강제합니다. 최초 DB
전처리 SQL은 DDL 권한이 있는 별도 계정으로 실행하고, Python 분석은
읽기 전용 계정으로 실행합니다.

코드는 다음 입력 테이블을 기본값으로 사용합니다.

- `public."필지별시나리오_grid_결과"`
- `public."연속지적도_일사량"`
- `public."연속지적도_dist"`
- `public."연속지적도_개별공시지가"`
- `public."연속지적도_영농형면적"`

테이블명은 실행 옵션으로 변경할 수 있습니다.

## 최초 1회 DB 준비

먼저 필수 인덱스를 준비하고, 농업진흥구역 겹침면적 입력 테이블을 생성한 뒤
검증합니다.

```powershell
psql -v ON_ERROR_STOP=1 -f sql/required_indexes.sql
psql -v ON_ERROR_STOP=1 -f sql/agrivoltaic_area_preprocess.sql
psql -v ON_ERROR_STOP=1 -f sql/agrivoltaic_area_validate.sql
```

전처리 SQL은 `public."농업진흥구역_buffer0"`와
`public."필지별시나리오_grid_결과"`를 사용합니다.

`CREATE INDEX CONCURRENTLY`가 중단되어 `INVALID` 인덱스가 남으면 같은
이름의 `IF NOT EXISTS` 재실행으로 복구되지 않습니다. `pg_indexes`와
`pg_index.indisvalid`로 해당 인덱스를 확인한 뒤, 정확한 인덱스 이름만
`DROP INDEX CONCURRENTLY`하고 인덱스 SQL을 다시 실행합니다.

현재 `dist`는 입력 결합 상태와 누락 건수 검증에 사용합니다. 기존 격자
코드의 계통연계비 식은 총비용과 원/kW 단위가 섞여 있어 이번 버전의
LCOE에는 반영하지 않았습니다. 단위가 확정되기 전까지 출력값을
`계통반영` 결과로 해석하면 안 됩니다.

## 실행

파라미터 Excel은 저장소에 포함하지 않습니다. 검증된 2025 기준 S1 파일의
로컬 경로를 전달합니다.

지역 하나:

```powershell
python parcel_land_runner.py `
  --adm-code 47830 `
  --parameter-file "C:\path\to\시장잠재량 Parameter_20250205_2025기준_S1.xlsx"
```

전국:

```powershell
python parcel_land_runner.py `
  --all `
  --parameter-file "C:\path\to\시장잠재량 Parameter_20250205_2025기준_S1.xlsx"
```

평상시에는 전국 서머리만 출력합니다. 상세 CSV와 PNG가 필요할 때만
`parcel_land_reporting.py` 상단의 다음 설정을 일시적으로 활성화합니다.

```python
SAVE_NATIONWIDE_DETAIL = True
CREATE_IMAGES = True
```

검증 후 두 설정을 다시 `False`로 되돌립니다.

## 출력

- `2. Output/필지별_전국상세결과.csv`
  - `PNU`, `COL_ADM_SE`
  - 토지형 및 영농형 시장잠재량 발전량·설비용량 지표
- `3. Image/필지별_전국서머리.png`
- 전국 서머리는 별도 CSV 없이 콘솔에 출력

## 테스트

```powershell
python -m pytest -q -p no:cacheprovider
```

현재 설계와 계산식은 [docs/design.md](docs/design.md), 구현·검증 과정은
[docs/implementation-plan.md](docs/implementation-plan.md)에 정리되어 있습니다.
