"""Дообучаемый ML-классификатор намерений голосового агента (TF-IDF char n-grams + LogReg)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Any, Iterable

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline

_DATASET_PATH = Path(__file__).with_name("voice_intent_dataset.json")
_MODEL_LOCK = threading.Lock()


@dataclass(frozen=True)
class IntentPrediction:
    intent: str
    confidence: float
    alternatives: list[tuple[str, float]]


class VoiceIntentClassifier:
    """Глубокий модуль классификации намерений: единый интерфейс predict / retrain / list_intents."""

    def __init__(self, dataset_path: Path = _DATASET_PATH) -> None:
        self._dataset_path = dataset_path
        self._catalog: dict[str, dict[str, Any]] = {}
        self._pipeline: Pipeline | None = None
        self._trained_count: int = 0
        self._extra_count: int = 0
        self._load_catalog()

    def _load_catalog(self) -> None:
        with self._dataset_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self._catalog = raw.get("intents", {})

    def intent_meta(self, intent: str) -> dict[str, Any]:
        return self._catalog.get(intent, {})

    def known_intents(self) -> list[str]:
        return list(self._catalog.keys())

    def default_prompts_for_role(self, role: str) -> list[str]:
        prompts: list[str] = []
        preferred_order = [
            "list_tasks",
            "create_task",
            "department_summary",
            "list_courses",
            "find_employee",
            "assign_course",
            "send_notification",
            "navigate_section",
        ]
        ordered = [k for k in preferred_order if k in self._catalog]
        ordered += [k for k in self._catalog if k not in ordered and k not in {"confirm_action", "cancel_action", "modify_pending"}]

        for intent_key in ordered:
            meta = self._catalog[intent_key]
            roles = meta.get("roles") or []
            if role in roles and meta.get("default_prompt"):
                prompts.append(str(meta["default_prompt"]))
        return prompts

    def list_intents(self) -> list[dict[str, Any]]:
        return [
            {
                "intent": key,
                "label": meta.get("label", key),
                "roles": meta.get("roles", []),
                "default_prompt": meta.get("default_prompt", ""),
                "base_examples_count": len(meta.get("examples", [])),
            }
            for key, meta in self._catalog.items()
        ]

    def _collect_training_data(
        self, extra_examples: Iterable[tuple[str, str]] = ()
    ) -> tuple[list[str], list[str], int]:
        texts: list[str] = []
        labels: list[str] = []
        for intent_key, meta in self._catalog.items():
            for sample in meta.get("examples", []):
                clean = str(sample).strip()
                if clean:
                    texts.append(clean)
                    labels.append(intent_key)

        extra_used = 0
        for intent_key, sample in extra_examples:
            clean = str(sample).strip()
            if clean and intent_key in self._catalog:
                texts.append(clean)
                labels.append(intent_key)
                extra_used += 1
        return texts, labels, extra_used

    @staticmethod
    def _build_pipeline() -> Pipeline:
        # Символьные n-граммы хорошо обобщают русские падежи и глагольные формы без морфоанализатора.
        return Pipeline(
            [
                (
                    "tfidf",
                    TfidfVectorizer(
                        analyzer="char_wb",
                        ngram_range=(2, 5),
                        lowercase=True,
                        sublinear_tf=True,
                        min_df=1,
                    ),
                ),
                (
                    "clf",
                    LogisticRegression(
                        max_iter=1000,
                        C=5.0,
                        class_weight="balanced",
                    ),
                ),
            ]
        )

    def fit(
        self,
        extra_examples: Iterable[tuple[str, str]] = (),
        *,
        evaluate: bool = False,
    ) -> dict[str, Any]:
        self._load_catalog()
        texts, labels, extra_used = self._collect_training_data(extra_examples)
        pipeline = self._build_pipeline()
        pipeline.fit(texts, labels)

        metrics: dict[str, Any] = {
            "num_intents": len(set(labels)),
            "num_examples": len(texts),
            "extra_examples": extra_used,
        }
        if evaluate:
            class_counts: dict[str, int] = {}
            for lbl in labels:
                class_counts[lbl] = class_counts.get(lbl, 0) + 1
            n_splits = min(5, min(class_counts.values())) if class_counts else 0
            if n_splits >= 2:
                cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
                f1_scores = cross_val_score(self._build_pipeline(), texts, labels, cv=cv, scoring="f1_macro")
                metrics["cv_f1_macro"] = round(float(f1_scores.mean()), 4)

        with _MODEL_LOCK:
            self._pipeline = pipeline
            self._trained_count = len(texts)
            self._extra_count = extra_used
        return metrics

    def ensure_trained(self, extra_examples: Iterable[tuple[str, str]] = ()) -> None:
        if self._pipeline is None:
            self.fit(extra_examples)

    def predict(
        self,
        text: str,
        *,
        extra_examples: Iterable[tuple[str, str]] = (),
    ) -> IntentPrediction:
        self.ensure_trained(extra_examples)
        clean = (text or "").strip()
        if not clean:
            return IntentPrediction(intent="unknown", confidence=0.0, alternatives=[])

        with _MODEL_LOCK:
            assert self._pipeline is not None
            probs = self._pipeline.predict_proba([clean])[0]
            classes = list(self._pipeline.classes_)

        ranked = sorted(
            ((str(cls), float(prob)) for cls, prob in zip(classes, probs)),
            key=lambda item: item[1],
            reverse=True,
        )
        top_intent, top_prob = ranked[0]
        return IntentPrediction(
            intent=top_intent,
            confidence=round(top_prob, 4),
            alternatives=[(name, round(score, 4)) for name, score in ranked[:3]],
        )

    @property
    def stats(self) -> dict[str, int]:
        return {
            "num_intents": len(self._catalog),
            "trained_examples": self._trained_count,
            "extra_examples": self._extra_count,
        }


_DEFAULT_CLASSIFIER = VoiceIntentClassifier()


def get_voice_intent_classifier() -> VoiceIntentClassifier:
    return _DEFAULT_CLASSIFIER
