-- ============================================================
-- Query 09: Inspect Cross-Product and Cross-User Duplicates
--
-- Objective:
-- Investigate actual repeated review content to determine
-- whether it represents generic text, copied content,
-- templates, or potential data-quality issues.
--
-- Output:
-- 1. Review title (truncated)
-- 2. Review body (truncated)
-- 3. Number of occurrences
-- 4. Number of products
-- 5. Number of product variations
-- 6. Number of reviewers
-- 7. Number of distinct ratings
--
-- This query is investigative.
-- No records are removed.
-- ============================================================

WITH normalized_reviews AS (

    SELECT

        parent_asin,
        asin,
        user_id,
        rating,

        NULLIF(
            LOWER(
                TRIM(
                    REGEXP_REPLACE(
                        COALESCE(title, ''),
                        '\s+',
                        ' ',
                        'g'
                    )
                )
            ),
            ''
        ) AS normalized_title,

        NULLIF(
            LOWER(
                TRIM(
                    REGEXP_REPLACE(
                        COALESCE(text, ''),
                        '\s+',
                        ' ',
                        'g'
                    )
                )
            ),
            ''
        ) AS normalized_text

    FROM read_parquet(
        'data/interim/appliances_reviews.parquet'
    )

),

duplicate_groups AS (

    SELECT

        normalized_title,
        normalized_text,

        COUNT(*) AS review_count,

        COUNT(DISTINCT parent_asin)
            AS product_count,

        COUNT(DISTINCT asin)
            AS variant_count,

        COUNT(DISTINCT user_id)
            AS user_count,

        COUNT(DISTINCT rating)
            AS distinct_rating_count,

        MIN(rating) AS minimum_rating,

        MAX(rating) AS maximum_rating

    FROM normalized_reviews

    WHERE

        normalized_text IS NOT NULL

        AND LENGTH(normalized_text) >= 20

    GROUP BY

        normalized_title,
        normalized_text

    HAVING

        COUNT(*) > 1

        AND (

            COUNT(DISTINCT parent_asin) > 1

            OR COUNT(DISTINCT user_id) > 1

        )

)

SELECT

    LEFT(
        COALESCE(normalized_title, ''),
        120
    ) AS review_title,

    LEFT(
        normalized_text,
        250
    ) AS review_body_sample,

    review_count,

    product_count,

    variant_count,

    user_count,

    distinct_rating_count,

    minimum_rating,

    maximum_rating

FROM duplicate_groups

ORDER BY

    product_count DESC,

    user_count DESC,

    review_count DESC

LIMIT 30;