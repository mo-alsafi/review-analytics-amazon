-- ============================================================
-- Query 10: Text Quality and Format Audit
--
-- Business question:
-- How much of the review text contains formatting issues,
-- extremely short content, or potentially irrelevant
-- contact information?
--
-- Audited characteristics:
-- 1. Blank review bodies
-- 2. Very short review bodies
-- 3. Very short combined title and body
-- 4. HTML tags
-- 5. HTML entities
-- 6. URLs
-- 7. Email addresses
-- 8. Phone-like numerical patterns
--
-- Important:
-- Phone-like matches are candidates, not confirmed
-- telephone numbers.
--
-- Original review text is not modified.
-- ============================================================

WITH review_text AS (

    SELECT

        TRIM(
            COALESCE(title, '')
        ) AS title_text,

        TRIM(
            COALESCE(text, '')
        ) AS body_text,

        TRIM(
            COALESCE(title, '') || ' ' ||
            COALESCE(text, '')
        ) AS combined_text

    FROM read_parquet(
        'data/interim/appliances_reviews.parquet'
    )

),

text_features AS (

    SELECT

        title_text,
        body_text,
        combined_text,

        LENGTH(body_text) AS body_length,

        LENGTH(combined_text) AS combined_length,

        REGEXP_MATCHES(
            combined_text,
            '<[/!]?[A-Za-z][^>]*>'
        ) AS has_html_tags,

        REGEXP_MATCHES(
            combined_text,
            '&([A-Za-z][A-Za-z0-9]+|#[0-9]{1,7}|#x[0-9A-Fa-f]+);'
        ) AS has_html_entities,

        REGEXP_MATCHES(
            combined_text,
            '(?i)(https?://|www\.)[^[:space:]]+'
        ) AS has_url,

        REGEXP_MATCHES(
            combined_text,
            '(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}'
        ) AS has_email,

        REGEXP_MATCHES(
            combined_text,
            '\+?[0-9][0-9 .()/-]{5,}[0-9]'
        ) AS has_numeric_pattern_candidate

    FROM review_text

),

summary AS (

    SELECT

        COUNT(*) AS total_reviews,

        COUNT(*) FILTER (
            WHERE body_length = 0
        ) AS blank_body_reviews,

        COUNT(*) FILTER (
            WHERE body_length BETWEEN 1 AND 20
        ) AS body_1_to_20_chars,

        COUNT(*) FILTER (
            WHERE body_length BETWEEN 1 AND 50
        ) AS body_1_to_50_chars,

        COUNT(*) FILTER (
            WHERE combined_length <= 20
        ) AS combined_text_20_chars_or_less,

        COUNT(*) FILTER (
            WHERE combined_length <= 50
        ) AS combined_text_50_chars_or_less,

        COUNT(*) FILTER (
            WHERE has_html_tags
        ) AS reviews_with_html_tags,

        COUNT(*) FILTER (
            WHERE has_html_entities
        ) AS reviews_with_html_entities,

        COUNT(*) FILTER (
            WHERE has_url
        ) AS reviews_with_urls,

        COUNT(*) FILTER (
            WHERE has_email
        ) AS reviews_with_email_addresses,

        COUNT(*) FILTER (
            WHERE has_numeric_pattern_candidate
        ) AS reviews_with_numeric_pattern_candidates

    FROM text_features

),

metrics AS (

    SELECT
        'total_reviews' AS metric,
        total_reviews AS metric_value
    FROM summary

    UNION ALL

    SELECT
        'blank_body_reviews',
        blank_body_reviews
    FROM summary

    UNION ALL

    SELECT
        'body_1_to_20_chars',
        body_1_to_20_chars
    FROM summary

    UNION ALL

    SELECT
        'body_1_to_50_chars',
        body_1_to_50_chars
    FROM summary

    UNION ALL

    SELECT
        'combined_text_20_chars_or_less',
        combined_text_20_chars_or_less
    FROM summary

    UNION ALL

    SELECT
        'combined_text_50_chars_or_less',
        combined_text_50_chars_or_less
    FROM summary

    UNION ALL

    SELECT
        'reviews_with_html_tags',
        reviews_with_html_tags
    FROM summary

    UNION ALL

    SELECT
        'reviews_with_html_entities',
        reviews_with_html_entities
    FROM summary

    UNION ALL

    SELECT
        'reviews_with_urls',
        reviews_with_urls
    FROM summary

    UNION ALL

    SELECT
        'reviews_with_email_addresses',
        reviews_with_email_addresses
    FROM summary

    UNION ALL

    SELECT
        'reviews_with_numeric_pattern_candidates',
        reviews_with_numeric_pattern_candidates
    FROM summary

)

SELECT

    metrics.metric,

    metrics.metric_value,

    ROUND(
        100.0 * metrics.metric_value /
        NULLIF(summary.total_reviews, 0),
        3
    ) AS review_share_pct

FROM metrics

CROSS JOIN summary

ORDER BY

    CASE
        WHEN metrics.metric = 'total_reviews'
            THEN 0
        ELSE 1
    END,

    metrics.metric;