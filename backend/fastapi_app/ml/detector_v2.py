"""Versioned Isolation Forest v2 with train/test split evaluation and responsible risk labels."""

from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from config import Config

from .features import FEATURE_NAMES, AnomalyFeatureInput, build_feature_vector

MODEL_VERSION = "iforest-v2-inr-6f"
DEFAULT_ARTIFACT_PATH = Path(__file__).resolve().parent / "artifacts" / "ml_model_v2.joblib"


def generate_synthetic_dataset(
    n_normal: int = 1200,
    n_anomalies: int = 150,
    seed: int = 42,
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Generate synthetic INR donation features strictly for baseline model training & evaluation.

    Returns (features_df, labels, raw_amounts_inr) where 0 = normal and 1 = anomaly.
    """
    rng = np.random.default_rng(seed)

    # Normal INR donors: ₹100 to ₹45,000 typical spread, plus ~8% benign high/festival donors creating realistic overlap.
    n_day = int(n_normal * 0.88)
    n_night_normal = n_normal - n_day
    normal_amounts = rng.lognormal(mean=7.4, sigma=1.05, size=n_normal)
    normal_amounts = np.clip(normal_amounts, 100.0, 95_000.0)
    normal_camp_avg = np.clip(rng.normal(loc=2500.0, scale=1400.0, size=n_normal), 500.0, 15_000.0)
    normal_ratios = np.clip(normal_amounts / np.maximum(normal_camp_avg, 500.0), 0.1, 9.0)
    normal_freq = rng.poisson(lam=0.55, size=n_normal)
    normal_failures = rng.choice([0, 1, 2], size=n_normal, p=[0.90, 0.08, 0.02])
    normal_changes = rng.choice([0, 1, 2], size=n_normal, p=[0.91, 0.07, 0.02])
    normal_hours = np.concatenate(
        [
            rng.integers(6, 24, size=n_day),
            rng.integers(0, 6, size=n_night_normal),
        ]
    )
    rng.shuffle(normal_hours)

    # Anomalous patterns: spikes, rapid bursts, payment-probe retries & ~15% stealthy overlapping cases.
    q = n_anomalies // 4
    rem = n_anomalies - (3 * q)

    spike_amounts = rng.uniform(180_000.0, 2_000_000.0, size=q)
    burst_amounts = rng.uniform(100.0, 3500.0, size=q)
    probe_amounts = rng.uniform(50.0, 22_000.0, size=q)
    stealth_amounts = rng.uniform(15_000.0, 75_000.0, size=rem)
    anom_amounts = np.concatenate([spike_amounts, burst_amounts, probe_amounts, stealth_amounts])

    anom_ratios = np.concatenate(
        [
            rng.uniform(10.0, 48.0, size=q),
            rng.uniform(0.4, 4.0, size=q),
            rng.uniform(0.5, 9.0, size=q),
            rng.uniform(3.0, 10.0, size=rem),
        ]
    )
    anom_freq = np.concatenate(
        [
            rng.integers(1, 5, size=q),
            rng.integers(5, 16, size=q),
            rng.integers(2, 8, size=q),
            rng.integers(2, 5, size=rem),
        ]
    )
    anom_failures = np.concatenate(
        [
            rng.integers(0, 3, size=q),
            rng.integers(0, 3, size=q),
            rng.integers(3, 10, size=q),
            rng.integers(1, 3, size=rem),
        ]
    )
    anom_changes = np.concatenate(
        [
            rng.integers(0, 2, size=q),
            rng.integers(1, 4, size=q),
            rng.integers(2, 7, size=q),
            rng.integers(0, 3, size=rem),
        ]
    )
    anom_hours = rng.choice([0, 1, 2, 3, 4, 5, 22, 23], size=n_anomalies)

    amounts = np.concatenate([normal_amounts, anom_amounts])
    ratios = np.concatenate([normal_ratios, anom_ratios])
    freqs = np.concatenate([normal_freq, anom_freq])
    failures = np.concatenate([normal_failures, anom_failures])
    changes = np.concatenate([normal_changes, anom_changes])
    hours = np.concatenate([normal_hours, anom_hours])
    labels = np.concatenate([np.zeros(n_normal, dtype=int), np.ones(n_anomalies, dtype=int)])

    df = pd.DataFrame(
        {
            "log_amount_inr": np.log1p(amounts),
            "amount_to_campaign_avg_ratio": ratios,
            "frequency_1h": freqs,
            "payment_failures_1h": failures,
            "account_changes_30m": changes,
            "hour_of_day": hours,
        },
        columns=list(FEATURE_NAMES),
    )
    return df, labels, amounts


class AnomalyDetectorV2:
    """Versioned INR anomaly scorer tracking real holdout metrics and non-calibrated disclaimers."""

    def __init__(self, artifact_path: str | Path | None = None):
        self.artifact_path = Path(artifact_path) if artifact_path else DEFAULT_ARTIFACT_PATH
        self.model: IsolationForest | None = None
        self.scaler: StandardScaler | None = None
        self.model_version: str = MODEL_VERSION
        self.evaluation_metrics: dict[str, Any] = {}
        self.trained_at: str | None = None
        if self.artifact_path.exists():
            self.load()

    def train_and_evaluate(
        self,
        *,
        n_normal: int = 1200,
        n_anomalies: int = 150,
        test_size: float = 0.25,
        seed: int = 42,
    ) -> dict[str, Any]:
        """Train scaler+IsolationForest strictly on X_train and evaluate on held-out X_test."""
        df, labels, raw_amounts = generate_synthetic_dataset(
            n_normal=n_normal, n_anomalies=n_anomalies, seed=seed
        )
        X_train, X_test, y_train, y_test, _, amt_test = train_test_split(
            df[list(FEATURE_NAMES)],
            labels,
            raw_amounts,
            test_size=test_size,
            stratify=labels,
            random_state=seed,
        )

        # Fit StandardScaler strictly on training split to prevent data leakage into holdout evaluation.
        self.scaler = StandardScaler()
        X_train_scaled = self.scaler.fit_transform(X_train)
        X_test_scaled = self.scaler.transform(X_test)

        contamination = max(0.02, min(0.30, float(y_train.mean())))
        self.model = IsolationForest(
            n_estimators=150,
            contamination=contamination,
            random_state=seed,
            max_samples="auto",
        )
        self.model.fit(X_train_scaled)

        y_pred = (self.model.predict(X_test_scaled) == -1).astype(int)
        # Higher anomaly_strength corresponds to lower IsolationForest score_samples.
        anomaly_strength = -self.model.score_samples(X_test_scaled)

        tp = int(((y_pred == 1) & (y_test == 1)).sum())
        fp = int(((y_pred == 1) & (y_test == 0)).sum())
        tn = int(((y_pred == 0) & (y_test == 0)).sum())
        fn = int(((y_pred == 0) & (y_test == 1)).sum())

        fpr = round(fp / (fp + tn), 4) if (fp + tn) > 0 else 0.0
        pr_auc = round(float(average_precision_score(y_test, anomaly_strength)), 4)

        # Evaluate responsible mitigation rate on benign small late-night gifts
        late_night_small_mask = (y_test == 0) & (amt_test <= 5000.0) & (X_test["hour_of_day"].to_numpy() <= 5)
        late_night_count = int(late_night_small_mask.sum())
        late_night_raw_fp = int((y_pred[late_night_small_mask] == 1).sum()) if late_night_count else 0

        self.trained_at = datetime.now(timezone.utc).isoformat()
        self.evaluation_metrics = {
            "dataset_type": "synthetic_holdout",
            "train_size": int(len(X_train)),
            "test_size": int(len(X_test)),
            "precision": round(float(precision_score(y_test, y_pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, y_pred, zero_division=0)), 4),
            "f1": round(float(f1_score(y_test, y_pred, zero_division=0)), 4),
            "pr_auc": pr_auc,
            "false_positive_rate": fpr,
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "late_night_small_samples": late_night_count,
            "late_night_small_raw_fp": late_night_raw_fp,
        }
        return dict(self.evaluation_metrics)

    def save(self, path: str | Path | None = None) -> Path:
        target = Path(path) if path else self.artifact_path
        target.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model_version": self.model_version,
                "feature_names": list(FEATURE_NAMES),
                "model": self.model,
                "scaler": self.scaler,
                "evaluation_metrics": self.evaluation_metrics,
                "trained_at": self.trained_at,
                "is_calibrated": False,
            },
            target,
        )
        return target

    def load(self, path: str | Path | None = None) -> bool:
        target = Path(path) if path else self.artifact_path
        try:
            bundle = joblib.load(target)
            self.model = bundle.get("model")
            self.scaler = bundle.get("scaler")
            self.model_version = str(bundle.get("model_version") or MODEL_VERSION)
            self.evaluation_metrics = dict(bundle.get("evaluation_metrics") or {})
            self.trained_at = bundle.get("trained_at")
            return self.model is not None and self.scaler is not None
        except Exception:
            self.model = None
            self.scaler = None
            return False

    def score_transaction(self, sample: AnomalyFeatureInput) -> dict[str, Any]:
        """Produce an uncalibrated anomaly assessment + plain-English behavioral reason codes."""
        vector = build_feature_vector(sample)
        reasons: list[str] = []

        if sample.amount_inr >= Config.FRAUD_HIGH_AMOUNT_THRESHOLD or (
            sample.campaign_donation_count >= 3
            and sample.campaign_avg_inr >= 500.0
            and sample.amount_inr >= max(25_000.0, sample.campaign_avg_inr * 5.0)
        ):
            reasons.append("UNUSUAL_DONATION_AMOUNT")
        if sample.frequency_1h >= Config.FRAUD_FREQUENCY_THRESHOLD:
            reasons.append("UNUSUAL_DONATION_FREQUENCY")
        if sample.payment_failures_1h >= Config.FRAUD_PAYMENT_FAILURES_THRESHOLD:
            reasons.append("REPEATED_PAYMENT_FAILURES")
        if sample.account_changes_30m >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
            reasons.append("RAPID_ACCOUNT_CHANGES")
        if sample.campaign_changes_1h >= Config.FRAUD_RAPID_CHANGES_THRESHOLD:
            reasons.append("RAPID_CAMPAIGN_CHANGES")
        if sample.verified_dispute_count > 0:
            reasons.append("VERIFIED_PAYMENT_DISPUTE")

        used_model = self.model is not None and self.scaler is not None
        if used_model:
            frame = pd.DataFrame([vector], columns=list(FEATURE_NAMES))
            scaled = self.scaler.transform(frame)
            ml_anomaly = bool(self.model.predict(scaled)[0] == -1)
            raw_score = float(self.model.score_samples(scaled)[0])
        else:
            ml_anomaly = bool(reasons) or (sample.amount_inr >= 100_000 and sample.frequency_1h >= 3)
            raw_score = -0.65 if ml_anomaly else -0.42

        false_positive_mitigated = False
        if ml_anomaly:
            corroborated = (
                bool(reasons)
                or sample.amount_inr >= 85_000.0
                or sample.frequency_1h >= 3
                or sample.payment_failures_1h >= 2
                or raw_score <= -0.64
            )
            if corroborated:
                reasons.append("ML_ANOMALY_PATTERN")
            else:
                false_positive_mitigated = True

        flagged = len(reasons) > 0
        if not flagged:
            risk_band = "Low"
        elif (
            "VERIFIED_PAYMENT_DISPUTE" in reasons
            or len(reasons) >= 2
            or (ml_anomaly and raw_score <= -0.64)
            or sample.amount_inr >= Config.FRAUD_HIGH_AMOUNT_THRESHOLD * 3
        ):
            risk_band = "High"
        else:
            risk_band = "Medium"

        return {
            "model_version": self.model_version if used_model else f"{self.model_version}-fallback",
            "mode": "IsolationForestV2" if used_model else "rule_based_fallback",
            "raw_anomaly_score": round(raw_score, 4),
            "ml_outlier_detected": ml_anomaly,
            "false_positive_mitigated": false_positive_mitigated,
            "risk_band": risk_band,
            "is_flagged": flagged,
            "is_calibrated": False,
            "disclaimer": "Uncalibrated anomaly score (not a fraud probability); requires human admin review.",
            "reason_codes": reasons,
            "features_used": dict(zip(FEATURE_NAMES, vector)),
        }

    def get_status(self) -> dict[str, Any]:
        return {
            "model_loaded": self.model is not None and self.scaler is not None,
            "model_version": self.model_version,
            "mode": "IsolationForestV2" if (self.model is not None and self.scaler is not None) else "rule_based_fallback",
            "artifact_path": str(os.path.basename(self.artifact_path)),
            "feature_names": list(FEATURE_NAMES),
            "is_calibrated": False,
            "trained_at": self.trained_at,
            "evaluation_metrics": self.evaluation_metrics,
        }


detector_v2 = AnomalyDetectorV2()
