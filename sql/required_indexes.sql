-- 필지별 토지형·영농형 Python 연산 전 1회 실행한다.
-- CREATE INDEX CONCURRENTLY는 트랜잭션 블록 밖에서 문장별로 실행해야 한다.
-- UNIQUE ... NULLS NOT DISTINCT는 PostgreSQL 15 이상이 필요하다.
-- B-tree는 행정코드/PNU 결합용이고 GiST는 농업진흥구역 공간결합용이다.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_parcel_scenario_adm_pnu
ON public."필지별시나리오_grid_결과" ("COL_ADM_SE", "PNU");

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_parcel_scenario_pnu
ON public."필지별시나리오_grid_결과" ("PNU") NULLS NOT DISTINCT;

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_parcel_irradiance_pnu
ON public."연속지적도_일사량" ("PNU");

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_parcel_distance_pnu
ON public."연속지적도_dist" ("PNU");

CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_land_price_pnu_year
ON public."연속지적도_개별공시지가" (
    "고유번호",
    "기준연도" DESC NULLS LAST
) INCLUDE ("공시지가") NULLS NOT DISTINCT;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_parcel_scenario_geom
ON public."필지별시나리오_grid_결과" USING gist ("geom");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_농업진흥구역_buffer0_geom
ON public."농업진흥구역_buffer0" USING gist ("geom");

ANALYZE public."필지별시나리오_grid_결과";
ANALYZE public."연속지적도_일사량";
ANALYZE public."연속지적도_dist";
ANALYZE public."연속지적도_개별공시지가";
ANALYZE public."농업진흥구역_buffer0";
