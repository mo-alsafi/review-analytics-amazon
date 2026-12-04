from collections import defaultdict
from pathlib import Path
import csv
import random
import re

import emoji

from py3langid.langid import (
    LanguageIdentifier,
    MODEL_FILE,
)

from src.audit_language_emoji import (
    PARQUET_FILE,
    SAMPLE_SIZE,
    MIN_ALPHA_CHARS,
    CONFIDENCE_THRESHOLD,
    load_deterministic_sample,
    prepare_language_text,
    count_alphabetic_characters,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "interim"
    / "language_validation_samples.csv"
)

RANDOM_SEED = 2026

SAMPLE_TARGETS = {
    "ENGLISH_CONFIDENT": 10,
    "SPANISH_CONFIDENT": 20,
    "LOW_CONFIDENCE": 20,
    "SHORT_TEXT": 10,
}


def safe_text_sample(title, body):
    """Prepare a short local inspection sample."""

    from html import unescape

    text = unescape(
        f"{title or ''} {body or ''}"
    )

    text = re.sub(
        r"<\/?[A-Za-z][^>]*>",
        " ",
        text,
    )

    text = re.sub(
        r"(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",
        "[EMAIL]",
        text,
    )

    text = re.sub(
        r"(?i)(https?://|www\.)[^\s]+",
        "[URL]",
        text,
    )

    text = re.sub(
        r"\s+",
        " ",
        text,
    ).strip()

    return text[:250]


def main():

    print("=" * 60)
    print("MANUAL LANGUAGE VALIDATION SAMPLE")
    print("=" * 60)

    if not PARQUET_FILE.exists():
        raise FileNotFoundError(PARQUET_FILE)

    detector = LanguageIdentifier.from_model_file(
        MODEL_FILE,
        norm_probs=True,
        min_confidence=0.0,
    )

    rows = load_deterministic_sample()

    groups = defaultdict(list)

    emoji_rows = []

    print(f"\nRetrieved {len(rows):,} reviews.")

    for index, (rating, timestamp, title, body) in enumerate(rows):

        original_text = (
            f"{title or ''} {body or ''}"
        )

        cleaned_text = prepare_language_text(
            title,
            body,
        )

        alpha_count = count_alphabetic_characters(
            cleaned_text
        )

        emoji_present = bool(
            emoji.emoji_list(original_text)
        )

        language = "NOT_EVALUATED"
        confidence = None
        group = None

        if alpha_count < MIN_ALPHA_CHARS:

            group = "SHORT_TEXT"

        else:

            language, confidence = detector.classify(
                cleaned_text
            )

            if language == "zxx" and confidence >= CONFIDENCE_THRESHOLD:

                group = "NON_LINGUISTIC"

            elif confidence < CONFIDENCE_THRESHOLD:

                group = "LOW_CONFIDENCE"

            elif language == "en":

                group = "ENGLISH_CONFIDENT"

            elif language == "es":

                group = "SPANISH_CONFIDENT"

            else:

                group = "OTHER_CONFIDENT"

        record = {
            "rating": rating,
            "language": language,
            "confidence": (
                round(confidence, 4)
                if confidence is not None
                else ""
            ),
            "alphabetic_characters": alpha_count,
            "emoji_present": emoji_present,
            "text_sample": safe_text_sample(
                title,
                body,
            ),
        }

        groups[group].append(record)

        if emoji_present:
            emoji_rows.append(record)

        if (index + 1) % 5000 == 0:

            print(
                f"Processed {index + 1:,} / {len(rows):,}"
            )

    # --------------------------------------------------------
    # Select deterministic manual samples
    # --------------------------------------------------------

    rng = random.Random(RANDOM_SEED)

    selected = []

    for group, target in SAMPLE_TARGETS.items():

        candidates = groups[group]

        samples = rng.sample(
            candidates,
            min(target, len(candidates)),
        )

        for record in samples:

            selected.append({
                "sample_group": group,
                **record,
            })

    # --------------------------------------------------------
    # Add a small emoji inspection sample
    # --------------------------------------------------------

    emoji_samples = rng.sample(
        emoji_rows,
        min(10, len(emoji_rows)),
    )

    for record in emoji_samples:

        selected.append({
            "sample_group": "EMOJI_PRESENT",
            **record,
        })

    # --------------------------------------------------------
    # Save locally
    # --------------------------------------------------------

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    fieldnames = [
        "sample_group",
        "rating",
        "language",
        "confidence",
        "alphabetic_characters",
        "emoji_present",
        "text_sample",
    ]

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
        )

        writer.writeheader()

        writer.writerows(selected)

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    print("\nSAMPLE AVAILABILITY")

    for group in SAMPLE_TARGETS:

        print(
            f"{group:25} {len(groups[group]):,}"
        )

    print(
        f"{'OTHER_CONFIDENT':25} "
        f"{len(groups['OTHER_CONFIDENT']):,}"
    )

    print(
        f"{'EMOJI_PRESENT':25} "
        f"{len(emoji_rows):,}"
    )

    print("\nSelected records:", len(selected))

    print("\nSaved local inspection file:")
    print(OUTPUT_FILE)

    print("\nDo not commit this file to GitHub.")


if __name__ == "__main__":
    main()