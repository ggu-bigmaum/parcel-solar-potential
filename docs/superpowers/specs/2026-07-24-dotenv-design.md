# `.env` 자동 로딩 설계

## 목표

프로젝트 루트의 로컬 `.env`에서 PostgreSQL 접속 환경변수를 자동으로
읽는다. 실제 `.env`는 Git에서 제외하고 `.env.example`만 공유한다.

## 동작

- `DatabaseConfig.from_env()`에 명시적 매핑이 없을 때만
  `parcel_land_runner.py`와 같은 폴더의 `.env`를 읽는다.
- 이미 프로세스에 설정된 환경변수는 `.env`보다 우선한다.
- 테스트처럼 명시적 환경변수 매핑을 전달하면 `.env`를 읽지 않는다.
- 비밀번호는 기존처럼 `repr`과 오류 메시지에서 숨긴다.

## 검증

- `.env`만으로 DB 설정을 구성하는 테스트
- OS 환경변수가 `.env`보다 우선하는 테스트
- 전체 회귀 테스트와 Git ignore 확인

