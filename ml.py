"""Small, explainable local ML utilities for Smart Wealth."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from math import log, sqrt
import re

TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.casefold())


def train_naive_bayes(records: Iterable[Mapping[str, object]]):
    """Train a multinomial Naive Bayes text classifier from labeled transactions."""
    class_documents: Counter[str] = Counter()
    word_counts: dict[str, Counter[str]] = defaultdict(Counter)
    vocabulary: set[str] = set()
    for record in records:
        category = str(record["category"])
        tokens = tokenize(str(record["description"]))
        class_documents[category] += 1
        word_counts[category].update(tokens)
        vocabulary.update(tokens)
    return class_documents, word_counts, vocabulary


def predict_naive_bayes(model, description: str) -> str:
    class_documents, word_counts, vocabulary = model
    if not class_documents:
        return "Other"
    total_documents = sum(class_documents.values())
    vocabulary_size = max(len(vocabulary), 1)
    tokens = tokenize(description)
    scores: dict[str, float] = {}
    for category, document_count in class_documents.items():
        total_words = sum(word_counts[category].values())
        score = log(document_count / total_documents)
        for token in tokens:
            score += log((word_counts[category][token] + 1) / (total_words + vocabulary_size))
        scores[category] = score
    return max(scores, key=scores.__getitem__)


def classification_metrics(actual: list[str], predicted: list[str]) -> dict[str, float]:
    labels = set(actual) | set(predicted)
    if not actual or not labels:
        return {"accuracy": 0.0, "precision": 0.0, "recall": 0.0, "f1": 0.0}
    precision_values = []
    recall_values = []
    f1_values = []
    for label in labels:
        true_positive = sum(a == label and p == label for a, p in zip(actual, predicted))
        false_positive = sum(a != label and p == label for a, p in zip(actual, predicted))
        false_negative = sum(a == label and p != label for a, p in zip(actual, predicted))
        precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
        recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        precision_values.append(precision)
        recall_values.append(recall)
        f1_values.append(f1)
    return {
        "accuracy": sum(a == p for a, p in zip(actual, predicted)) / len(actual),
        "precision": sum(precision_values) / len(precision_values),
        "recall": sum(recall_values) / len(recall_values),
        "f1": sum(f1_values) / len(f1_values),
    }


def evaluate_classifier(records: Sequence[Mapping[str, object]], keyword_predict: Callable[[str], str]) -> dict[str, object] | None:
    """Use a deterministic 80/20 holdout split to compare ML and keyword rules."""
    if len(records) < 5 or len({str(row["category"]) for row in records}) < 2:
        return None
    ordered = sorted(records, key=lambda row: (str(row["transaction_date"]), int(str(row["id"]))))
    test_size = max(1, round(len(ordered) * 0.2))
    training, test = ordered[:-test_size], ordered[-test_size:]
    model = train_naive_bayes(training)
    actual = [str(row["category"]) for row in test]
    ml_predictions = [predict_naive_bayes(model, str(row["description"])) for row in test]
    keyword_predictions = [keyword_predict(str(row["description"])) for row in test]
    return {
        "training_count": len(training), "test_count": len(test),
        "ml": classification_metrics(actual, ml_predictions),
        "keyword": classification_metrics(actual, keyword_predictions),
    }


def forecast_monthly_expenses(records: Iterable[Mapping[str, object]]) -> dict[str, object] | None:
    monthly: dict[str, float] = defaultdict(float)
    for record in records:
        amount = float(str(record["amount"]))
        if amount < 0:
            monthly[str(record["transaction_date"])[:7]] += abs(amount)
    months = sorted(monthly)[-6:]
    if len(months) < 2:
        return None
    values = [monthly[month] for month in months]
    indices = list(range(len(values)))
    mean_x = sum(indices) / len(indices)
    mean_y = sum(values) / len(values)
    denominator = sum((x - mean_x) ** 2 for x in indices)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(indices, values)) / denominator
    forecast = max(0.0, mean_y + slope * (len(values) - mean_x))
    year, month = map(int, months[-1].split("-"))
    next_month = f"{year + (month == 12):04d}-{1 if month == 12 else month + 1:02d}"
    return {"months": months, "values": values, "next_month": next_month, "forecast": forecast, "trend": slope}


def detect_expense_anomalies(records: Iterable[Mapping[str, object]], threshold: float = 2.0) -> list[dict[str, object]]:
    expenses = [record for record in records if float(str(record["amount"])) < 0]
    amounts = [abs(float(str(record["amount"]))) for record in expenses]
    if len(amounts) < 5:
        return []
    mean = sum(amounts) / len(amounts)
    deviation = sqrt(sum((amount - mean) ** 2 for amount in amounts) / len(amounts))
    if not deviation:
        return []
    anomalies = []
    for record, amount in zip(expenses, amounts):
        z_score = (amount - mean) / deviation
        if z_score >= threshold:
            anomalies.append({
                "id": record["id"], "description": record["description"], "amount": amount,
                "transaction_date": record["transaction_date"], "z_score": z_score,
                "reason": f"{amount:.2f} SAR is {z_score:.1f} standard deviations above your average expense of {mean:.2f} SAR.",
            })
    return sorted(anomalies, key=lambda item: float(str(item["z_score"])), reverse=True)
