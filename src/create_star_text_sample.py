from pathlib import Path
import csv
import sys

import duckdb


# ============================================================
# Configuration
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PARQUET_FILE = (
    PROJECT_ROOT
    / "data"
    / "interim"
    / "appliances_reviews.parquet"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "interim"
    / "star_text_validation_sample.csv"
)

SAMPLE_PER_RATING = 50


# ============================================================
# Sampling
# ============================================================

def load_sample():

    connection = duckdb.connect(
        database=":memory:"
    )

    query = """

        WITH candidates AS (

            SELECT

                rating,

                parent_asin,

                asin,

                user_id,

                timestamp,

                CAST(
                    EPOCH_MS(timestamp)
                    AS DATE
                ) AS review_date,

                COALESCE(title, '') AS title,

                COALESCE(text, '') AS body,

                NULLIF(

                    LOWER(

                        TRIM(

                            REGEXP_REPLACE(

                                COALESCE(title, ''),

                                '\\s+',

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

                                '\\s+',

                                ' ',

                                'g'

                            )

                        )

                    ),

                    ''

                ) AS normalized_body

            FROM read_parquet(?)

            WHERE

                rating IN (1, 5)

                AND LENGTH(

                    TRIM(

                        COALESCE(title, '')

                        || ' '

                        || COALESCE(text, '')

                    )

                ) > 0

        ),

        unique_reviews AS (

            SELECT *

            FROM candidates

            QUALIFY ROW_NUMBER() OVER (

                PARTITION BY

                    rating,

                    asin,

                    parent_asin,

                    user_id,

                    timestamp,

                    normalized_title,

                    normalized_body

                ORDER BY

                    title,

                    body

            ) = 1

        ),

        ranked AS (

            SELECT

                *,

                CONCAT_WS(

                    '|',

                    COALESCE(asin, ''),

                    COALESCE(parent_asin, ''),

                    COALESCE(user_id, ''),

                    CAST(timestamp AS VARCHAR),

                    CAST(rating AS VARCHAR),

                    COALESCE(normalized_title, ''),

                    COALESCE(normalized_body, '')

                ) AS sample_key

            FROM unique_reviews

        ),

        sampled AS (

            SELECT

                *,

                ROW_NUMBER() OVER (

                    PARTITION BY rating

                    ORDER BY

                        MD5(sample_key),

                        sample_key

                ) AS sample_rank

            FROM ranked

        ),

        sample_statistics AS (

            SELECT

                COUNT(*) AS unique_candidate_count

            FROM unique_reviews

        )

        SELECT

            sampled.rating,

            sampled.parent_asin,

            sampled.asin,

            sampled.review_date,

            sampled.title,

            sampled.body,

            sample_statistics.unique_candidate_count

        FROM sampled

        CROSS JOIN sample_statistics

        WHERE

            sampled.sample_rank <= ?

        ORDER BY

            sampled.rating,

            sampled.sample_rank

    """

    try:

        rows = connection.execute(

            query,

            [

                str(PARQUET_FILE),

                SAMPLE_PER_RATING,

            ],

        ).fetchall()

    finally:

        connection.close()

    return rows


# ============================================================
# Main
# ============================================================

def main():

    print("=" * 65)

    print("STAR VS. TEXT VALIDATION SAMPLE")

    print("=" * 65)

    if not PARQUET_FILE.exists():

        raise FileNotFoundError(
            PARQUET_FILE
        )

    rows = load_sample()

    rating_counts = {
        1: 0,
        5: 0,
    }

    unique_candidate_count = (
        rows[0][6]
        if rows
        else 0
    )

    if not rows:

        raise ValueError(
            "No reviews were selected."
        )

    fieldnames = [

        "sample_id",

        "rating",

        "parent_asin",

        "asin",

        "review_date",

        "title",

        "body",

        "text_sentiment",

        "experience_scope",

        "star_text_alignment",

        "notes",

    ]

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(

        OUTPUT_FILE,

        "w",

        encoding="utf-8-sig",

        newline=""

    ) as file:

        writer = csv.DictWriter(

            file,

            fieldnames=fieldnames

        )

        writer.writeheader()

        for row in rows:

            (

                rating,

                parent_asin,

                asin,

                review_date,

                title,

                body,

                _,

            ) = row

            rating = int(rating)

            rating_counts[rating] += 1

            prefix = (
                "ONE"
                if rating == 1
                else "FIVE"
            )

            writer.writerow({

                "sample_id": (

                    f"{prefix}_"
                    f"{rating_counts[rating]:03d}"

                ),

                "rating": rating,

                "parent_asin": parent_asin,

                "asin": asin,

                "review_date": review_date,

                "title": title,

                "body": body,

                "text_sentiment": "",

                "experience_scope": "",

                "star_text_alignment": "",

                "notes": "",

            })

    print(
        f"\nUnique candidate reviews: "
        f"{unique_candidate_count:,}"
    )

    print(
        f"One-star reviews: "
        f"{rating_counts[1]}"
    )

    print(
        f"Five-star reviews: "
        f"{rating_counts[5]}"
    )

    print(
        f"Total selected: "
        f"{len(rows)}"
    )

    print("\nSaved inspection file:")

    print(OUTPUT_FILE)

    print("\nSAMPLING COMPLETED SUCCESSFULLY")


if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        print(
            f"\nERROR: {error}",
            file=sys.stderr
        )

        sys.exit(1)