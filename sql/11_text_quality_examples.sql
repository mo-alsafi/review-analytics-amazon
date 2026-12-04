-- ============================================================
-- Query 11: Inspect Text Quality Examples
--
-- Objective:
-- Investigate the actual text behind the patterns
-- identified by Query 10.
--
-- Categories:
-- 1. HTML-like tags
-- 2. Phone-like patterns
-- 3. URLs
-- 4. Very short review bodies
--
-- Contact information is masked in the output.
--
-- This query is investigative.
-- No records are modified.
-- ============================================================

WITH review_text AS (

    SELECT

        asin,
        user_id,
        timestamp,
        rating,

        COALESCE(title, '') AS title_text,

        COALESCE(text, '') AS body_text,

        COALESCE(title, '') || ' ' ||
        COALESCE(text, '') AS combined_text

    FROM read_parquet(
        'data/interim/appliances_reviews.parquet'
    )

),

classified_reviews AS (

    SELECT

        *,

        LENGTH(TRIM(body_text)) AS body_length,

        CASE

            WHEN REGEXP_MATCHES(
                combined_text,
                '<[/!]?[A-Za-z][^>]*>'
            )
            THEN 'HTML_TAG'

            WHEN REGEXP_MATCHES(
                combined_text,
                '\+?[0-9][0-9 .()/-]{5,}[0-9]'
            )
            THEN 'PHONE_LIKE'

            WHEN REGEXP_MATCHES(
                combined_text,
                '(?i)(https?://|www\.)[^[:space:]]+'
            )
            THEN 'URL'

            WHEN LENGTH(TRIM(body_text)) BETWEEN 1 AND 20
            THEN 'SHORT_BODY'

        END AS issue_type

    FROM review_text

),

masked_reviews AS (

    SELECT

        *,

        LEFT(

            REGEXP_REPLACE(

                REGEXP_REPLACE(

                    REGEXP_REPLACE(

                        combined_text,

                        '(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}',

                        '[EMAIL]',

                        'g'

                    ),

                    '(?i)(https?://|www\.)[^[:space:]]+',

                    '[URL]',

                    'g'

                ),

                '\+?[0-9][0-9 .()/-]{5,}[0-9]',

                '[PHONE_LIKE]',

                'g'

            ),

            300

        ) AS masked_sample

    FROM classified_reviews

    WHERE issue_type IS NOT NULL

),

ranked_examples AS (

    SELECT

        issue_type,

        rating,

        body_length,

        masked_sample,

        ROW_NUMBER() OVER (

            PARTITION BY issue_type

            ORDER BY HASH(

                asin,

                user_id,

                timestamp,

                combined_text

            )

        ) AS sample_rank

    FROM masked_reviews

)

SELECT

    issue_type,

    rating,

    body_length,

    masked_sample

FROM ranked_examples

WHERE sample_rank <= 8

ORDER BY

    CASE issue_type

        WHEN 'HTML_TAG' THEN 1

        WHEN 'PHONE_LIKE' THEN 2

        WHEN 'URL' THEN 3

        WHEN 'SHORT_BODY' THEN 4

    END,

    sample_rank;