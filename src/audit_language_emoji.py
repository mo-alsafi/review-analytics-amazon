from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sys

import duckdb
import emoji

from py3langid.langid import (
    LanguageIdentifier,
    MODEL_FILE,
)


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

MANIFEST_FILE = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "manifest.json"
)

REPORT_DIR = PROJECT_ROOT / "reports"

REPORT_FILE = (
    REPORT_DIR / "language_emoji_audit.json"
)

SAMPLE_SIZE = 30_000

MIN_ALPHA_CHARS = 15

CONFIDENCE_THRESHOLD = 0.80


# ============================================================
# Text preparation
# ============================================================

def prepare_language_text(title, body):
    """
    Prepare combined review text for language detection.

    Original review text is never modified.
    """

    text = f"{title or ''} {body or ''}"

    # Decode HTML entities.
    from html import unescape

    text = unescape(text)

    # Remove video metadata.
    text = re.sub(
        r"\[\[VIDEOID:.*?\]\]",
        " ",
        text,
        flags=re.IGNORECASE,
    )

    # Remove HTML tags while preserving their contents.
    text = re.sub(
        r"</?[A-Za-z][^>]*>",
        " ",
        text,
    )

    # Remove email addresses from language input.
    text = re.sub(
        r"(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
        " ",
        text,
    )

    # Remove URLs from language input.
    text = re.sub(
        r"(?i)(https?://|www\.)[^\s]+",
        " ",
        text,
    )

    # Emojis are analyzed separately.
    text = emoji.replace_emoji(
        text,
        replace=" ",
    )

    # Normalize whitespace.
    text = re.sub(
        r"\s+",
        " ",
        text,
    ).strip()

    return text


def count_alphabetic_characters(text):
    """
    Count Unicode alphabetic characters.
    """

    return sum(
        character.isalpha()
        for character in text
    )


# ============================================================
# Deterministic sampling
# ============================================================

def load_deterministic_sample():
    """
    Retrieve a reproducible hash-ranked sample.

    The sample is selected inside DuckDB.
    The complete dataset is never loaded into pandas.
    """

    connection = duckdb.connect(
        database=":memory:"
    )

    query = """
        WITH source_reviews AS (

            SELECT

                rating,

                timestamp,

                COALESCE(title, '') AS title,

                COALESCE(text, '') AS body,

                CONCAT_WS(

                    '|',

                    COALESCE(asin, ''),

                    COALESCE(parent_asin, ''),

                    COALESCE(user_id, ''),

                    CAST(timestamp AS VARCHAR),

                    CAST(rating AS VARCHAR),

                    COALESCE(title, ''),

                    COALESCE(text, '')

                ) AS sample_key

            FROM read_parquet(?)

        )

        SELECT

            rating,

            timestamp,

            title,

            body

        FROM source_reviews

        ORDER BY

            HASH(sample_key),

            sample_key

        LIMIT ?
    """

    try:

        rows = connection.execute(
            query,
            [
                str(PARQUET_FILE),
                SAMPLE_SIZE,
            ],
        ).fetchall()

    finally:
        connection.close()

    return rows


# ============================================================
# Wilson confidence interval
# ============================================================

def wilson_interval(successes, total):
    """
    Calculate a Wilson 95% confidence interval.
    """

    if total == 0:
        return None

    z = 1.96

    proportion = successes / total

    denominator = (
        1 + (z**2 / total)
    )

    center = (

        proportion + z**2 / (2 * total)

    ) / denominator

    margin = (

        z * (

            proportion * (1 - proportion) / total
            + z**2 / (4 * total**2)

        ) ** 0.5

    ) / denominator

    return {

        "lower_pct": round(
            (center - margin) * 100,
            3,
        ),

        "upper_pct": round(
            (center + margin) * 100,
            3,
        ),

    }


# ============================================================
# Main audit
# ============================================================

def main():

    print("=" * 65)
    print("LANGUAGE AND EMOJI AUDIT")
    print("=" * 65)

    # --------------------------------------------------------
    # 1. Validate files
    # --------------------------------------------------------

    if not PARQUET_FILE.exists():
        raise FileNotFoundError(PARQUET_FILE)

    if not MANIFEST_FILE.exists():
        raise FileNotFoundError(MANIFEST_FILE)

    with open(
        MANIFEST_FILE,
        "r",
        encoding="utf-8",
    ) as file:

        manifest = json.load(file)

    total_dataset_reviews = (
        manifest["review_row_count"]
    )

    # --------------------------------------------------------
    # 2. Retrieve sample
    # --------------------------------------------------------

    print("\nLoading deterministic sample...")

    rows = load_deterministic_sample()

    sample_size = len(rows)

    if sample_size == 0:
        raise ValueError("The sample contains no reviews.")

    print(f"Sample reviews: {sample_size:,}")

    print(
        f"Dataset reviews: {total_dataset_reviews:,}"
    )

    # --------------------------------------------------------
    # 3. Initialize language detector
    # --------------------------------------------------------

    print("\nInitializing py3langid...")

    detector = (
        LanguageIdentifier.from_model_file(
            MODEL_FILE,

            norm_probs=True,

            min_confidence=CONFIDENCE_THRESHOLD,
        )
    )

    # --------------------------------------------------------
    # 4. Emoji analysis and language preparation
    # --------------------------------------------------------

    emoji_review_count = 0

    emoji_occurrences = Counter()

    eligible_texts = []

    short_or_empty_count = 0

    for rating, timestamp, title, body in rows:

        original_text = (
            f"{title or ''} {body or ''}"
        )

        # ----------------------------------------------------
        # Emoji analysis
        # ----------------------------------------------------

        found_emojis = emoji.emoji_list(
            original_text
        )

        if found_emojis:

            emoji_review_count += 1

            emoji_occurrences.update(

                item["emoji"]
                for item in found_emojis

            )

        # ----------------------------------------------------
        # Language text preparation
        # ----------------------------------------------------

        cleaned_text = prepare_language_text(
            title,
            body,
        )

        alpha_count = (
            count_alphabetic_characters(
                cleaned_text
            )
        )

        if alpha_count < MIN_ALPHA_CHARS:

            short_or_empty_count += 1

            continue

        eligible_texts.append(
            cleaned_text
        )

    # --------------------------------------------------------
    # 5. Language classification
    # --------------------------------------------------------

    print(
        f"\nEligible reviews: "
        f"{len(eligible_texts):,}"
    )

    print("\nDetecting languages...")

    language_counts = Counter()

    non_linguistic_count = 0

    low_confidence_count = 0

    processed_count = 0

    for text in eligible_texts:

        language, confidence = (
            detector.classify(text)
        )

        processed_count += 1

        if language == "und":

            low_confidence_count += 1

        elif language == "zxx":

            non_linguistic_count += 1

        else:

            language_counts[language] += 1

        if processed_count % 2_500 == 0:

            print(
                f"Processed {processed_count:,} "
                f"/ {len(eligible_texts):,}"
            )

    # --------------------------------------------------------
    # 6. Calculate language metrics
    # --------------------------------------------------------

    classified_language_count = sum(
        language_counts.values()
    )

    english_count = (
        language_counts.get("en", 0)
    )

    non_english_count = (
        classified_language_count - english_count
    )

    english_share = (

        100.0 * english_count
        / classified_language_count

        if classified_language_count
        else 0.0

    )

    non_english_share = (

        100.0 * non_english_count
        / classified_language_count

        if classified_language_count
        else 0.0

    )

    # --------------------------------------------------------
    # 7. Calculate emoji metrics
    # --------------------------------------------------------

    emoji_share = (
        100.0
        * emoji_review_count
        / sample_size
    )

    emoji_interval = wilson_interval(
        emoji_review_count,
        sample_size,
    )

    total_emoji_occurrences = sum(
        emoji_occurrences.values()
    )

    # --------------------------------------------------------
    # 8. Build report
    # --------------------------------------------------------

    report = {

        "dataset": "Amazon Reviews 2023",

        "category": "Appliances",

        "created_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),

        "sample": {

            "selection": (
                "Deterministic hash-ranked sample"
            ),

            "sample_size": sample_size,

            "dataset_size": total_dataset_reviews,

        },

        "language": {

            "detector": "py3langid",

            "minimum_alphabetic_characters": (
                MIN_ALPHA_CHARS
            ),

            "normalized_score_threshold": (
                CONFIDENCE_THRESHOLD
            ),

            "eligible_reviews": len(
                eligible_texts
            ),

            "short_or_empty_reviews": (
                short_or_empty_count
            ),

            "confident_language_reviews": (
                classified_language_count
            ),

            "confident_non_linguistic_reviews": (
                non_linguistic_count
            ),

            "low_confidence_reviews": (
                low_confidence_count
            ),

            "english_share_of_classified_pct": (
                round(english_share, 3)
            ),

            "non_english_share_of_classified_pct": (
                round(non_english_share, 3)
            ),

            "language_counts": dict(
                language_counts.most_common()
            ),

        },

        "emoji": {

            "reviews_with_emoji": (
                emoji_review_count
            ),

            "review_share_pct": (
                round(emoji_share, 3)
            ),

            "wilson_95_pct": emoji_interval,

            "total_emoji_occurrences": (
                total_emoji_occurrences
            ),

            "unique_emoji_count": (
                len(emoji_occurrences)
            ),

            "top_20_emojis": [

                {
                    "emoji": symbol,

                    "occurrences": count,

                }

                for symbol, count
                in emoji_occurrences.most_common(20)

            ],

        },

    }

    # --------------------------------------------------------
    # 9. Save aggregate report
    # --------------------------------------------------------

    REPORT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    with open(
        REPORT_FILE,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            report,
            file,
            indent=4,
            ensure_ascii=False,
        )

    # --------------------------------------------------------
    # 10. Display results
    # --------------------------------------------------------

    print("\n" + "=" * 65)
    print("LANGUAGE RESULTS")
    print("=" * 65)

    print(
        f"Eligible reviews: "
        f"{len(eligible_texts):,}"
    )

    print(
        f"Short/empty reviews: "
        f"{short_or_empty_count:,}"
    )

    print(
        f"Confident language classifications: "
        f"{classified_language_count:,}"
    )

    print(
        f"Non-linguistic classifications: "
        f"{non_linguistic_count:,}"
    )

    print(
        f"Low-confidence classifications: "
        f"{low_confidence_count:,}"
    )

    print(
        f"English share of classified languages: "
        f"{english_share:.2f}%"
    )

    print(
        f"Non-English share of classified languages: "
        f"{non_english_share:.2f}%"
    )

    print("\nLANGUAGE DISTRIBUTION")

    for language, count in (
        language_counts.most_common()
    ):

        share = (

            100.0 * count
            / classified_language_count

            if classified_language_count
            else 0.0

        )

        print(
            f"{language:10} "
            f"{count:8,} "
            f"{share:8.2f}%"
        )

    print("\n" + "=" * 65)
    print("EMOJI RESULTS")
    print("=" * 65)

    print(
        f"Reviews containing emoji: "
        f"{emoji_review_count:,}"
    )

    print(
        f"Emoji review share: "
        f"{emoji_share:.3f}%"
    )

    if emoji_interval:

        print(
            "Wilson 95% interval: "
            f"{emoji_interval['lower_pct']:.3f}% - "
            f"{emoji_interval['upper_pct']:.3f}%"
        )

    print(
        f"Total emoji occurrences: "
        f"{total_emoji_occurrences:,}"
    )

    print(
        f"Unique emoji types: "
        f"{len(emoji_occurrences):,}"
    )

    print("\nTOP 20 EMOJIS")

    for symbol, count in (
        emoji_occurrences.most_common(20)
    ):

        print(
            f"{symbol:8} {count:,}"
        )

    print("\nReport saved:")
    print(REPORT_FILE)

    print("\nAUDIT COMPLETED SUCCESSFULLY")


if __name__ == "__main__":

    try:
        main()

    except Exception as error:

        print(
            f"\nERROR: {error}",
            file=sys.stderr,
        )

        sys.exit(1)