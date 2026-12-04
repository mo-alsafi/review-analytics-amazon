-- ============================================================
-- Query 08: Duplicate Review Audit
--
-- Business question:
-- How frequently does duplicate review content appear
-- in the Appliances dataset?
--
-- Duplicate patterns:
-- 1. Duplicate review signatures
-- 2. Duplicate normalized title + body
-- 3. Duplicate normalized body text
--
-- Normalization:
-- 1. Lowercase
-- 2. Trim leading/trailing whitespace
-- 3. Collapse repeated whitespace
--
-- Note:
-- Duplicate detection does not automatically
-- mean records should be removed.
-- ============================================================

WITH normalized_reviews AS (

    SELECT

        asin,
        parent_asin,
        user_id,
        timestamp,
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

-- ------------------------------------------------------------
-- 1. Same reviewer, product, timestamp, rating and text
-- ------------------------------------------------------------

duplicate_signatures AS (

    SELECT

        asin,
        parent_asin,
        user_id,
        timestamp,
        rating,
        normalized_title,
        normalized_text,

        COUNT(*) AS copy_count

    FROM normalized_reviews

    GROUP BY

        asin,
        parent_asin,
        user_id,
        timestamp,
        rating,
        normalized_title,
        normalized_text

    HAVING COUNT(*) > 1

),

-- ------------------------------------------------------------
-- 2. Same normalized title and body
-- ------------------------------------------------------------

duplicate_title_body AS (

    SELECT

        normalized_title,
        normalized_text,

        COUNT(*) AS copy_count,

        COUNT(DISTINCT parent_asin)
            AS product_count,

        COUNT(DISTINCT user_id)
            AS user_count,

        MIN(
            LENGTH(COALESCE(normalized_text, ''))
        ) AS body_length

    FROM normalized_reviews

    WHERE

        normalized_title IS NOT NULL
        OR normalized_text IS NOT NULL

    GROUP BY

        normalized_title,
        normalized_text

    HAVING COUNT(*) > 1

),

-- ------------------------------------------------------------
-- 3. Same normalized review body, regardless of title
-- ------------------------------------------------------------

duplicate_body AS (

    SELECT

        normalized_text,

        COUNT(*) AS copy_count,

        COUNT(DISTINCT parent_asin)
            AS product_count,

        COUNT(DISTINCT user_id)
            AS user_count,

        MIN(
            LENGTH(normalized_text)
        ) AS body_length

    FROM normalized_reviews

    WHERE

        normalized_text IS NOT NULL

        AND LENGTH(normalized_text) >= 20

    GROUP BY normalized_text

    HAVING COUNT(*) > 1

)

-- ------------------------------------------------------------
-- Final summary
-- ------------------------------------------------------------

SELECT

    'total_reviews' AS metric,

    COUNT(*)::BIGINT AS metric_value

FROM normalized_reviews

UNION ALL

SELECT

    'duplicate_signature_groups',

    COUNT(*)::BIGINT

FROM duplicate_signatures

UNION ALL

SELECT

    'reviews_in_duplicate_signature_groups',

    COALESCE(SUM(copy_count), 0)::BIGINT

FROM duplicate_signatures

UNION ALL

SELECT

    'excess_duplicate_signature_rows',

    COALESCE(SUM(copy_count - 1), 0)::BIGINT

FROM duplicate_signatures

UNION ALL

SELECT

    'duplicate_title_body_groups_20plus',

    COUNT(*)::BIGINT

FROM duplicate_title_body

WHERE body_length >= 20

UNION ALL

SELECT

    'reviews_in_duplicate_title_body_groups_20plus',

    COALESCE(SUM(copy_count), 0)::BIGINT

FROM duplicate_title_body

WHERE body_length >= 20

UNION ALL

SELECT

    'title_body_groups_across_multiple_products',

    COUNT(*)::BIGINT

FROM duplicate_title_body

WHERE

    body_length >= 20

    AND product_count > 1

UNION ALL

SELECT

    'title_body_groups_across_multiple_users',

    COUNT(*)::BIGINT

FROM duplicate_title_body

WHERE

    body_length >= 20

    AND user_count > 1

UNION ALL

SELECT

    'duplicate_body_groups_20plus',

    COUNT(*)::BIGINT

FROM duplicate_body

UNION ALL

SELECT

    'reviews_in_duplicate_body_groups_20plus',

    COALESCE(SUM(copy_count), 0)::BIGINT

FROM duplicate_body;