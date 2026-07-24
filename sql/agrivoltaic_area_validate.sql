\set ON_ERROR_STOP on

DO $$
DECLARE
    result_count bigint;
    invalid_count bigint;
    above_parcel_count bigint;
    unmatched_count bigint;
BEGIN
    SELECT
        count(*),
        count(*) FILTER (
            WHERE "PNU" IS NULL
               OR btrim("PNU"::text) = ''
               OR "농업진흥구역면적" IS NULL
               OR "농업진흥구역면적" IN (
                    'NaN'::double precision,
                    'Infinity'::double precision,
                    '-Infinity'::double precision
               )
               OR "농업진흥구역면적" <= 0
        )
    INTO result_count, invalid_count
    FROM public."연속지적도_영농형면적";

    IF result_count = 0 THEN
        RAISE EXCEPTION '영농형 면적 결과가 0건입니다.';
    END IF;
    IF invalid_count > 0 THEN
        RAISE EXCEPTION '영농형 면적 결과에 비정상 행이 %건 있습니다.',
            invalid_count;
    END IF;

    SELECT
        count(*) FILTER (
            WHERE agriculture."농업진흥구역면적"
                > parcel."필지면적"
                  + GREATEST(1e-6, abs(parcel."필지면적") * 1e-9)
        ),
        count(*) FILTER (
            WHERE parcel."PNU" IS NULL
        )
    INTO above_parcel_count, unmatched_count
    FROM public."연속지적도_영농형면적" AS agriculture
    LEFT JOIN public."필지별시나리오_grid_결과" AS parcel
      ON parcel."PNU" = agriculture."PNU";

    IF above_parcel_count > 0 THEN
        RAISE EXCEPTION '농업진흥구역면적이 필지면적을 초과한 행이 %건 있습니다.',
            above_parcel_count;
    END IF;
    IF unmatched_count > 0 THEN
        RAISE EXCEPTION '원본 필지에 매칭되지 않는 PNU가 %건 있습니다.',
            unmatched_count;
    END IF;
END
$$;

SELECT
    count(*) AS "행수",
    count(*) FILTER (
        WHERE "PNU" IS NULL
           OR btrim("PNU"::text) = ''
    ) AS "비정상_PNU",
    count(*) FILTER (
        WHERE "농업진흥구역면적" IS NULL
           OR "농업진흥구역면적" IN (
                'NaN'::double precision,
                'Infinity'::double precision,
                '-Infinity'::double precision
           )
           OR "농업진흥구역면적" <= 0
    ) AS "비정상_면적",
    min("농업진흥구역면적") AS "최소면적",
    max("농업진흥구역면적") AS "최대면적",
    sum("농업진흥구역면적") AS "합계면적"
FROM public."연속지적도_영농형면적";

SELECT
    count(*) FILTER (
        WHERE agriculture."농업진흥구역면적"
            > parcel."필지면적"
              + GREATEST(1e-6, abs(parcel."필지면적") * 1e-9)
    ) AS "필지면적_초과",
    count(*) FILTER (
        WHERE parcel."PNU" IS NULL
    ) AS "원본_PNU_미매칭"
FROM public."연속지적도_영농형면적" AS agriculture
LEFT JOIN public."필지별시나리오_grid_결과" AS parcel
  ON parcel."PNU" = agriculture."PNU";

SELECT
    agriculture."PNU",
    parcel."필지면적",
    agriculture."농업진흥구역면적",
    agriculture."농업진흥구역면적" - parcel."필지면적" AS "초과면적"
FROM public."연속지적도_영농형면적" AS agriculture
JOIN public."필지별시나리오_grid_결과" AS parcel
  ON parcel."PNU" = agriculture."PNU"
WHERE agriculture."농업진흥구역면적"
    > parcel."필지면적"
      + GREATEST(1e-6, abs(parcel."필지면적") * 1e-9)
ORDER BY "초과면적" DESC
LIMIT 10;

SELECT
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = '연속지적도_영농형면적'
ORDER BY indexname;
