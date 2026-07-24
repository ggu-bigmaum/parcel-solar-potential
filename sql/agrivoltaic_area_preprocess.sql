-- 영농형 면적 입력자료를 1회 생성한다.
-- 최종 시장잠재량 결과가 아니라 일사량/dist처럼 재사용하는 PNU 입력자료다.
-- psql 또는 DBeaver 자동커밋 상태에서 이 파일 전체를 실행한다.

\set ON_ERROR_STOP on

BEGIN;

SET LOCAL work_mem = '512MB';
SET LOCAL maintenance_work_mem = '1GB';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public."농업진흥구역_buffer0"
    ) THEN
        RAISE EXCEPTION '농업진흥구역 원본이 비어 있습니다.';
    END IF;
END
$$;

CREATE TABLE public."농업진흥구역_union_subdivide_build" AS
WITH dissolved AS (
    SELECT ST_UnaryUnion(
        ST_Collect("geom")
    ) AS "geom"
    FROM public."농업진흥구역_buffer0"
),
subdivided AS (
    SELECT (
        ST_Dump(
            ST_Subdivide("geom", 256)
        )
    )."geom" AS "geom"
    FROM dissolved
)
SELECT
    row_number() OVER ()::bigint AS "id",
    "geom"::geometry(Polygon, 32652) AS "geom"
FROM subdivided;

CREATE INDEX idx_agriculture_union_subdivide_build_geom
ON public."농업진흥구역_union_subdivide_build"
USING gist ("geom");

ANALYZE public."농업진흥구역_union_subdivide_build";

CREATE TABLE public."연속지적도_영농형면적_build" AS
WITH intersections AS MATERIALIZED (
    SELECT
        parcel."PNU",
        parcel."필지면적",
        ST_Area(
            ST_Intersection(
                parcel."geom",
                agriculture."geom"
            )
        )::double precision AS "겹침면적"
    FROM public."농업진흥구역_union_subdivide_build" AS agriculture
    JOIN public."필지별시나리오_grid_결과" AS parcel
      ON parcel."geom" && agriculture."geom"
     AND ST_Intersects(parcel."geom", agriculture."geom")
)
SELECT
    "PNU",
    LEAST(
        SUM("겹침면적"),
        MAX("필지면적")
    )::double precision AS "농업진흥구역면적"
FROM intersections
WHERE "겹침면적" > 0
GROUP BY "PNU";

CREATE UNIQUE INDEX uq_parcel_agrivoltaic_area_pnu
ON public."연속지적도_영농형면적_build" ("PNU");

ANALYZE public."연속지적도_영농형면적_build";

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM public."연속지적도_영농형면적_build"
    ) THEN
        RAISE EXCEPTION '영농형 면적 결과가 0건입니다.';
    END IF;
END
$$;

ALTER TABLE public."연속지적도_영농형면적_build"
RENAME TO "연속지적도_영농형면적";

DROP TABLE public."농업진흥구역_union_subdivide_build";

COMMIT;
