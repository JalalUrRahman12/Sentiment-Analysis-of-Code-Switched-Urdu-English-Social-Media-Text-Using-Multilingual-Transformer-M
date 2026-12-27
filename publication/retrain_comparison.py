"""Leakage-aware model comparison for the project corpus.

Run from the project root, preferably in Google Colab with a GPU:
    python publication/retrain_comparison.py --seeds 42

The source CSV is project-labeled as SentiMix Hinglish. These random splits are
not the official SentiMix partitions. Do not describe the results as Urdu-English.
The script deduplicates exact NFC-normalized text before making common stratified
80/10/10 splits. Test data is evaluated once after validation-based checkpoint
selection. It writes outputs under publication/comparison_runs/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import re
import statistics
import time
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split, StratifiedGroupKFold
from sklearn.pipeline import FeatureUnion, Pipeline
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer
import transformers
import sklearn


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Assignment 3" / "code_switched_sentiment_dataset_merged.csv"
OUT = ROOT / "publication" / "comparison_runs"
MODEL_NAME = "bert-base-multilingual-cased"
LABELS = ["negative", "neutral", "positive"]
LABEL_TO_ID = {label: i for i, label in enumerate(LABELS)}


def normalize_exact(text: object) -> str:
    return unicodedata.normalize("NFC", str(text)).strip()


def clean_baseline(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"@\w+", " ", text)
    text = re.sub(r"#(\w+)", r"\1", text)
    text = text.lower()
    text = re.sub(r"[^\w\s\u0600-\u06FF!?]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def make_splits(data: pd.DataFrame, seed: int, group_clean=False):
    if group_clean:
        groups = data['baseline_text'].map(lambda s: hashlib.sha256(s.encode()).hexdigest())
        outer = StratifiedGroupKFold(n_splits=10, shuffle=True, random_state=seed)
        rest_i, test_i = next(outer.split(data, data.sentiment, groups))
        rest = data.iloc[rest_i]
        inner = StratifiedGroupKFold(n_splits=9, shuffle=True, random_state=seed)
        train_i, valid_i = next(inner.split(rest, rest.sentiment, groups.iloc[rest_i]))
        train, valid, test = rest.iloc[train_i].copy(), rest.iloc[valid_i].copy(), data.iloc[test_i].copy()
        a,b,c = (set(f.baseline_text) for f in (train,valid,test))
        assert not (a & b or a & c or b & c), 'Clean input group overlap'
        return train, valid, test
    train, holdout = train_test_split(
        data,
        test_size=0.2,
        random_state=seed,
        stratify=data["sentiment"],
    )
    valid, test = train_test_split(
        holdout,
        test_size=0.5,
        random_state=seed,
        stratify=holdout["sentiment"],
    )
    return train.copy(), valid.copy(), test.copy()


def metrics(y_true, y_pred) -> dict:
    p, r, f, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=LABELS, average="macro", zero_division=0
    )
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "gold_labels": list(y_true),
        "predicted_labels": list(y_pred),
        "macro_precision": float(p),
        "macro_recall": float(r),
        "macro_f1": float(f),
        "per_class": classification_report(
            y_true,
            y_pred,
            labels=LABELS,
            output_dict=True,
            zero_division=0,
        ),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=LABELS).tolist(),
    }


def fit_logistic(train, valid, test, seed, char_features=False):
    word = TfidfVectorizer(max_features=5000, ngram_range=(1, 2))
    if char_features:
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
        features = word
    model = Pipeline(
        [
            ("tfidf", features),
            (
                "classifier",
                LogisticRegression(
                    C=1.0,
                    max_iter=500,
                    class_weight="balanced",
                    random_state=seed,
                ),
            ),
        ]
    )
    model.fit(train["baseline_text"], train["sentiment"])
    return metrics(test["sentiment"], model.predict(test["baseline_text"]))


class Vocabulary:
    def __init__(self, sentences, max_size=10000, min_freq=2):
        self.word_to_id = {"<PAD>": 0, "<UNK>": 1}
        counts = Counter(word for text in sentences for word in text.split())
        for token, count in counts.most_common():
            if count < min_freq or len(self.word_to_id) >= max_size + 2:
                continue
            self.word_to_id[token] = len(self.word_to_id)

    def encode(self, text, max_len):
        ids = [self.word_to_id.get(token, 1) for token in text.split()[:max_len]]
        return ids + [0] * (max_len - len(ids))


class TextDataset(Dataset):
    def __init__(self, frame, vocabulary, max_len=60):
        self.texts = frame["baseline_text"].tolist()
        self.labels = [LABEL_TO_ID[label] for label in frame["sentiment"]]
        self.vocabulary = vocabulary
        self.max_len = max_len

    def __len__(self):
        return len(self.texts)

    def __getitem__(self, index):
        words = self.texts[index].split()[: self.max_len]
        length = max(1, len(words))
        return (
            torch.tensor(self.vocabulary.encode(self.texts[index], self.max_len)),
            torch.tensor(self.labels[index], dtype=torch.long),
            torch.tensor(length, dtype=torch.long),
        )


class BiLSTMClassifier(nn.Module):
    def __init__(self, vocab_size, embedding_dim=100, hidden_dim=128, dropout=0.3):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=0)
        self.lstm = nn.LSTM(
            embedding_dim,
            hidden_dim,
            num_layers=2,
            bidirectional=True,
            batch_first=True,
            dropout=dropout,
        )
        self.dropout = nn.Dropout(dropout)
        self.classifier = nn.Linear(hidden_dim * 2, len(LABELS))

    def forward(self, tokens, lengths):
        embedded = self.dropout(self.embedding(tokens))
        packed = pack_padded_sequence(
            embedded, lengths.cpu(), batch_first=True, enforce_sorted=False
        )
        _, (hidden, _) = self.lstm(packed)
        pooled = torch.cat((hidden[-2], hidden[-1]), dim=1)
        return self.classifier(self.dropout(pooled))


def fit_bilstm(train, valid, test, seed, device, epochs=5, batch_size=64):
    set_seed(seed)
    vocab = Vocabulary(train["baseline_text"].tolist())
    loaders = {
        name: DataLoader(
            TextDataset(frame, vocab),
            batch_size=batch_size,
            shuffle=(name == "train"),
        )
        for name, frame in (("train", train), ("validation", valid), ("test", test))
    }
    model = BiLSTMClassifier(len(vocab.word_to_id)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-5)
    criterion = nn.CrossEntropyLoss()
    best_state, best_f1, best_epoch, patience = None, -1.0, 0, 0

    for epoch in range(epochs):
        model.train()
        for tokens, labels, lengths in loaders["train"]:
            tokens, labels = tokens.to(device), labels.to(device)
            optimizer.zero_grad()
            loss = criterion(model(tokens, lengths), labels)
            loss.backward()
            optimizer.step()
        model.eval()
        gold, pred = [], []
        with torch.no_grad():
            for tokens, labels, lengths in loaders["validation"]:
                logits = model(tokens.to(device), lengths)
                pred.extend(logits.argmax(1).cpu().tolist())
                gold.extend(labels.tolist())
        current_f1 = metrics(
            [LABELS[i] for i in gold], [LABELS[i] for i in pred]
        )["macro_f1"]
        print(
            f"  BiLSTM epoch={epoch + 1} validation_macro_f1={current_f1:.4f}",
            flush=True,
        )
        if current_f1 > best_f1:
            best_f1, best_epoch, patience = current_f1, epoch + 1, 0
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
        else:
            patience += 1
            if patience >= 2:
                break

    model.load_state_dict(best_state)
    model.to(device).eval()
    gold, pred = [], []
    with torch.no_grad():
        for tokens, labels, lengths in loaders["test"]:
            logits = model(tokens.to(device), lengths)
            pred.extend(logits.argmax(1).cpu().tolist())
            gold.extend(labels.tolist())
    result = metrics([LABELS[i] for i in gold], [LABELS[i] for i in pred])
    result["selected_epoch"] = best_epoch
    OUT.joinpath(f"bilstm_seed_{seed}.pt").parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"state_dict": best_state, "word_to_id": vocab.word_to_id, "seed": seed},
        OUT / f"bilstm_seed_{seed}.pt",
    )
    return result


class TransformerDataset(Dataset):
    def __init__(self, frame, tokenizer, max_len=60):
        self.texts = frame["text"].tolist()
        self.labels = [LABEL_TO_ID[label] for label in frame["sentiment"]]
        self.tokenizer = tokenizer
        self.max_len = max_len

    def __len__(self):
        return len(self.texts)

    def __getitem__(self, index):
        encoded = self.tokenizer(
            self.texts[index],
            max_length=self.max_len,
            truncation=True,
            padding="max_length",
            return_tensors="pt",
        )
        return {
            "input_ids": encoded["input_ids"].squeeze(0),
            "attention_mask": encoded["attention_mask"].squeeze(0),
            "labels": torch.tensor(self.labels[index], dtype=torch.long),
        }


def fit_mbert(train, valid, test, seed, device, epochs=3, batch_size=16, max_len=60):
    set_seed(seed)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    loaders = {
        name: DataLoader(
            TransformerDataset(frame, tokenizer, max_len),
            batch_size=batch_size,
            shuffle=(name == "train"),
        )
        for name, frame in (("train", train), ("validation", valid), ("test", test))
    }
    model = AutoModelForSequenceClassification.from_pretrained(
        MODEL_NAME, num_labels=len(LABELS)
    ).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-5)
    best_state, best_f1, best_epoch, patience = None, -1.0, 0, 0

    for epoch in range(epochs):
        model.train()
        for batch in loaders["train"]:
            batch = {key: value.to(device) for key, value in batch.items()}
            optimizer.zero_grad()
            loss = model(**batch).loss
            loss.backward()
            optimizer.step()
        model.eval()
        gold, pred = [], []
        with torch.no_grad():
            for batch in loaders["validation"]:
                labels = batch["labels"]
                inputs = {key: value.to(device) for key, value in batch.items() if key != "labels"}
                logits = model(**inputs).logits
                pred.extend(logits.argmax(1).cpu().tolist())
                gold.extend(labels.tolist())
        current_f1 = metrics(
            [LABELS[i] for i in gold], [LABELS[i] for i in pred]
        )["macro_f1"]
        if current_f1 > best_f1:
            best_f1, best_epoch, patience = current_f1, epoch + 1, 0
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}
        else:
            patience += 1
            if patience >= 2:
                break

    model.load_state_dict(best_state)
    model.to(device).eval()
    gold, pred = [], []
    with torch.no_grad():
        for batch in loaders["test"]:
            labels = batch["labels"]
            inputs = {key: value.to(device) for key, value in batch.items() if key != "labels"}
            logits = model(**inputs).logits
            pred.extend(logits.argmax(1).cpu().tolist())
            gold.extend(labels.tolist())
    result = metrics([LABELS[i] for i in gold], [LABELS[i] for i in pred])
    result["selected_epoch"] = best_epoch
    model.save_pretrained(OUT / f"mbert_seed_{seed}")
    tokenizer.save_pretrained(OUT / f"mbert_seed_{seed}")
    return result


def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--group-clean', action='store_true', help='Keep identical cleaned inputs in one partition')
    parser.add_argument('--require-gpu', action='store_true')
    parser.add_argument("--seeds", nargs="+", type=int, default=[42])
    parser.add_argument("--epochs-bilstm", type=int, default=5)
    parser.add_argument("--epochs-mbert", type=int, default=3)
    parser.add_argument("--max-length", type=int, default=60)
    parser.add_argument("--batch-size-mbert", type=int, default=16)
    parser.add_argument(
        "--models",
        nargs="+",
        choices=("lr_word", "lr_word_char", "bilstm", "mbert"),
        default=["lr_word", "lr_word_char", "bilstm", "mbert"],
    )
    args = parser.parse_args()
    if args.group_clean:
        OUT = ROOT / 'publication' / 'grouped_model_runs'
    if args.require_gpu and not torch.cuda.is_available():
        raise RuntimeError('GPU required: select a GPU runtime before starting this experiment.')

    # Large default thread pools can make short recurrent workloads slower on CPU.
    torch.set_num_threads(min(4, torch.get_num_threads()))
    torch.set_num_interop_threads(1)
    OUT.mkdir(parents=True, exist_ok=True)
    source = pd.read_csv(SOURCE)
    source["normalized_exact_text"] = source["text"].map(normalize_exact)
    conflicts = source.groupby("normalized_exact_text")["sentiment"].nunique().gt(1).sum()
    if conflicts:
        raise ValueError(f"{conflicts} normalized exact texts have conflicting labels")
    data = source.drop_duplicates("normalized_exact_text", keep="first").reset_index(drop=True)
    data["baseline_text"] = data["text"].map(clean_baseline)
    data["sentiment"] = data["sentiment"].str.lower()
    if set(data["sentiment"]) != set(LABELS):
        raise ValueError(f"Unexpected sentiment labels: {sorted(set(data['sentiment']))}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    all_runs = []
    split_rows = []
    for seed in args.seeds:
        set_seed(seed)
        train, valid, test = make_splits(data, seed, args.group_clean)
        for split_name, frame in (("train", train), ("validation", valid), ("test", test)):
            split_rows.extend(
                {"seed": seed, "row_index": int(index), "split": split_name}
                for index in frame.index
            )
        common = {"seed": seed, "train_n": len(train), "valid_n": len(valid), "test_n": len(test)}

        models = [
            ("lr_word", lambda: fit_logistic(train, valid, test, seed, False)),
            ("lr_word_char", lambda: fit_logistic(train, valid, test, seed, True)),
            ("bilstm", lambda: fit_bilstm(train, valid, test, seed, device, args.epochs_bilstm)),
            (
                "mbert",
                lambda: fit_mbert(
                    train,
                    valid,
                    test,
                    seed,
                    device,
                    args.epochs_mbert,
                    args.batch_size_mbert,
                    args.max_length,
                ),
            ),
        ]
        for name, train_and_evaluate in models:
            if name not in args.models:
                continue
            print(f"seed={seed} model={name} device={device}", flush=True)
            started = time.perf_counter()
            result = train_and_evaluate()
            all_runs.append(
                {
                    **common,
                    "model": name,
                    "test_row_indices": [int(i) for i in test.index],
                    "duration_seconds": time.perf_counter() - started,
                    **result,
                }
            )
            (OUT / f'completed_{name}_seed_{seed}.json').write_text(json.dumps(all_runs[-1], indent=2), encoding='utf-8')

    run_slug = "_".join(args.models) + "_seeds_" + "-".join(map(str, args.seeds))
    results_path = OUT / f"results_{run_slug}.json"
    split_path = OUT / f"split_manifest_{run_slug}.csv"
    pd.DataFrame(split_rows).to_csv(split_path, index=False)
    summary = {}
    for model_name in sorted({run["model"] for run in all_runs}):
        rows = [run for run in all_runs if run["model"] == model_name]
        summary[model_name] = {}
        for metric_name in ("accuracy", "macro_precision", "macro_recall", "macro_f1"):
            values = [row[metric_name] for row in rows]
            summary[model_name][metric_name] = {
                "mean": statistics.mean(values),
                "sample_sd": statistics.stdev(values) if len(values) > 1 else None,
            }
    results_path.write_text(
        json.dumps(
            {
                "source": str(SOURCE.relative_to(ROOT)),
                "device": str(device),
                "gpu_name": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
                "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "group_clean": args.group_clean,
                "python_version": platform.python_version(),
                "torch_version": torch.__version__,
                "transformers_version": transformers.__version__,
                "scikit_learn_version": sklearn.__version__,
                "model_name": MODEL_NAME,
                "seeds": args.seeds,
                "models": args.models,
                "max_length": args.max_length,
                "epochs_bilstm": args.epochs_bilstm,
                "epochs_mbert": args.epochs_mbert,
                "batch_size_mbert": args.batch_size_mbert,
                "n_unique_exact_texts": len(data),
                "all_exact_text_labels_consistent": True,
                "official_splits_used": False,
                "mean_and_sample_sd_across_seeds": summary,
                "results": all_runs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved results to {results_path}")


if __name__ == "__main__":
    main()
