"""Duplicate audit and reproducible CPU TF-IDF baselines for the project data.

Run from the project root:
    python publication/audit_and_baseline.py

This does not modify assignment files or the source CSVs. It writes machine-readable
results to publication/baseline_results.json. The assignment identifies the CSV
as SentiMix Hinglish; it is not a Roman Urdu-English dataset.
"""

from __future__ import annotations

import json
import hashlib
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Assignment 3" / "code_switched_sentiment_dataset_merged.csv"
OUTPUT = ROOT / "publication" / "baseline_results.json"
MANIFEST = ROOT / "publication" / "deduplicated_split_manifest.csv"
SEEDS = [17, 42, 123, 2025, 2026]


def normalize(text: object) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"@\w+", " ", text)
    text = re.sub(r"#(\w+)", r"\1", text)
    text = text.lower()
    text = re.sub(r"[^\w\s\u0600-\u06FF!?]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def make_model(kind: str) -> Pipeline:
    word = TfidfVectorizer(max_features=5000, ngram_range=(1, 2))
    if kind == "word":
        features = word
    elif kind == "word_char":
        features = FeatureUnion(
            [
                ("word", word),
                (
                    "char",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(3, 5),
                        min_df=2,
                        max_features=30000,
                    ),
                ),
            ]
        )
    else:
        raise ValueError(kind)
    return Pipeline(
        [
            ("tfidf", features),
            (
                "classifier",
                LogisticRegression(
                    C=1.0,
                    max_iter=500,
                    class_weight="balanced",
                    random_state=0,
                ),
            ),
        ]
    )


def split_once(frame: pd.DataFrame, seed: int):
    train, holdout = train_test_split(
        frame,
        test_size=0.2,
        random_state=seed,
        stratify=frame["sentiment"],
    )
    valid, test = train_test_split(
        holdout,
        test_size=0.5,
        random_state=seed,
        stratify=holdout["sentiment"],
    )
    return train, valid, test


def main() -> None:
    raw = pd.read_csv(SOURCE)
    required = {"id", "text", "sentiment"}
    if not required.issubset(raw.columns):
        raise ValueError(f"Expected columns {sorted(required)}, found {list(raw.columns)}")
    if raw["text"].isna().any() or raw["sentiment"].isna().any():
        raise ValueError("Missing text or label values require explicit handling")

    canonical = raw.copy()
    canonical["text"] = canonical["text"].map(lambda x: unicodedata.normalize("NFC", str(x)).strip())
    label_conflicts = int(canonical.groupby("text")["sentiment"].nunique().gt(1).sum())
    if label_conflicts:
        raise ValueError(f"Found {label_conflicts} duplicated texts with conflicting labels")

    dedup = canonical.drop_duplicates(subset="text", keep="first").reset_index(drop=True)
    dedup["clean"] = dedup["text"].map(normalize)

    # Reproduce the prior random-row split and count exact text leakage.
    legacy_train, _, legacy_test = split_once(canonical, 42)
    legacy_train_text = set(legacy_train["text"])
    legacy_leaked_rows = int(legacy_test["text"].isin(legacy_train_text).sum())
    legacy_train = legacy_train.copy()
    legacy_test = legacy_test.copy()
    legacy_train["clean"] = legacy_train["text"].map(normalize)
    legacy_test["clean"] = legacy_test["text"].map(normalize)
    legacy_word = make_model("word")
    legacy_word.fit(legacy_train["clean"], legacy_train["sentiment"])
    legacy_pred = legacy_word.predict(legacy_test["clean"])
    legacy_precision, legacy_recall, legacy_f1, _ = precision_recall_fscore_support(
        legacy_test["sentiment"], legacy_pred, average="macro", zero_division=0
    )
    legacy_metrics = {
        "accuracy": accuracy_score(legacy_test["sentiment"], legacy_pred),
        "macro_precision": legacy_precision,
        "macro_recall": legacy_recall,
        "macro_f1": legacy_f1,
    }

    runs = []
    manifest_rows = []
    for seed in SEEDS:
        train, valid, test = split_once(dedup, seed)
        for split_name, split_frame in (("train", train), ("validation", valid), ("test", test)):
            manifest_rows.extend(
                {
                    "seed": seed,
                    "deduplicated_row_index": int(row_index),
                    "split": split_name,
                    "sentiment": str(row["sentiment"]),
                }
                for row_index, row in split_frame.iterrows()
            )
        for kind in ("word", "word_char"):
            model = make_model(kind)
            model.fit(train["clean"], train["sentiment"])
            pred = model.predict(test["clean"])
            precision, recall, f1, _ = precision_recall_fscore_support(
                test["sentiment"], pred, average="macro", zero_division=0
            )
            runs.append(
                {
                    "seed": seed,
                    "model": kind,
                    "train_n": len(train),
                    "validation_n": len(valid),
                    "test_n": len(test),
                    "accuracy": accuracy_score(test["sentiment"], pred),
                    "macro_precision": precision,
                    "macro_recall": recall,
                    "macro_f1": f1,
                }
            )

    summary = {}
    results = pd.DataFrame(runs)
    for model, group in results.groupby("model"):
        summary[model] = {
            metric: {
                "mean": float(group[metric].mean()),
                "sd_sample": float(group[metric].std(ddof=1)),
            }
            for metric in ("accuracy", "macro_precision", "macro_recall", "macro_f1")
        }

    report = {
        "source_csv": str(SOURCE.relative_to(ROOT)),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "python_version": sys.version.split()[0],
        "scikit_learn_version": sklearn.__version__,
        "source_rows": len(raw),
        "unique_exact_texts": len(dedup),
        "duplicate_rows_removed": len(raw) - len(dedup),
        "duplicate_text_label_conflicts": label_conflicts,
        "raw_class_counts": {str(k): int(v) for k, v in raw["sentiment"].value_counts().items()},
        "deduplicated_class_counts": {str(k): int(v) for k, v in dedup["sentiment"].value_counts().items()},
        "legacy_random_row_split_seed_42": {
            "train_n": len(legacy_train),
            "test_n": len(legacy_test),
            "test_rows_seen_in_train": legacy_leaked_rows,
            "test_leak_fraction": legacy_leaked_rows / len(legacy_test),
            "word_tfidf_logistic_regression_metrics": legacy_metrics,
        },
        "protocol": {
            "deduplication": "NFC-normalized exact text, keep first; duplicate texts have consistent labels",
            "split": "stratified 80/10/10 row split after exact deduplication",
            "seeds": SEEDS,
            "preprocessing": "NFC, URL/mention removal, hashtag text retention, lowercase, existing regex noise filter",
            "word_features": "TF-IDF word unigrams/bigrams, max_features=5000",
            "char_features": "additional TF-IDF char_wb 3-5 grams, min_df=2, max_features=30000",
            "classifier": "LogisticRegression(C=1.0, max_iter=500, class_weight=balanced)",
        },
        "split_manifest_csv": str(MANIFEST.relative_to(ROOT)),
        "per_seed_runs": runs,
        "summary_mean_and_sample_sd": summary,
        "caveat": "These are new CPU LR baselines on the supplied CSV, not a full model comparison. The supplied corpus is Hinglish, not Urdu-English. No official split files are present, so these random stratified splits are not the official benchmark protocol.",
    }
    pd.DataFrame(manifest_rows).to_csv(MANIFEST, index=False)
    OUTPUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
