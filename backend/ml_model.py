# ml_model.py - Donation anomaly detection using Isolation Forest.
#
# Features used per donation:
#   - amount        : how much money was donated
#   - frequency     : how many donations this same donor made in the last hour
#   - hour_of_day   : 0-23, when the donation happened
#
# Isolation Forest isolates anomalies (rather than profiling "normal" points):
# outliers are easy to separate from the rest of the data with very few
# random splits, so they get a lower ("more negative") score.

import os
import numpy as np
import joblib
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from config import Config


class AnomalyDetector:
    def __init__(self, model_path=None):
        self.model_path = model_path or Config.ML_MODEL_PATH
        self.model = None
        self.scaler = None
        if os.path.exists(self.model_path):
            self.load_model()

    def prepare_features(self, amount, frequency, hour_of_day):
        return np.array([[float(amount), int(frequency), int(hour_of_day) % 24]], dtype=float)

    def train(self, X):
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)
        self.model = IsolationForest(
            n_estimators=100,
            contamination=0.1,
            random_state=42,
            max_samples="auto",
        )
        self.model.fit(X_scaled)

    def predict(self, amount, frequency, hour_of_day):
        """Returns (is_suspicious: bool, anomaly_score: float)."""
        amount = float(amount)
        frequency = max(0, int(frequency))
        hour_of_day = int(hour_of_day) % 24

        if self.model is None or self.scaler is None:
            return self._rule_based_check(amount, frequency, hour_of_day)

        features = self.prepare_features(amount, frequency, hour_of_day)
        features_scaled = self.scaler.transform(features)

        prediction = self.model.predict(features_scaled)[0]     # -1 anomaly, 1 normal
        score = self.model.score_samples(features_scaled)[0]     # lower = more anomalous

        return bool(prediction == -1), float(score)

    @staticmethod
    def get_risk_level(is_suspicious, anomaly_score):
        """Classify a transaction as Low, Medium, or High risk."""
        if not is_suspicious:
            return "Low"
        try:
            score = float(anomaly_score)
        except (TypeError, ValueError):
            return "Medium"
        if score <= -0.64:
            return "High"
        return "Medium"

    def get_status(self):
        """Return metadata about the loaded anomaly detection model."""
        return {
            "model_loaded": self.model is not None and self.scaler is not None,
            "mode": "IsolationForest" if (self.model is not None and self.scaler is not None) else "rule_based_fallback",
            "n_estimators": getattr(self.model, "n_estimators", None) if self.model is not None else None,
            "contamination": getattr(self.model, "contamination", None) if self.model is not None else None,
        }

    def _rule_based_check(self, amount, frequency, hour_of_day):
        """Fallback used only if no trained model file exists yet."""
        suspicious = False
        score = 0.0
        if amount > 10000:
            suspicious, score = True, -0.5
        if frequency > 10:
            suspicious, score = True, -0.6
        if hour_of_day in (2, 3, 4):
            suspicious, score = True, -0.4
        return suspicious, score

    def save_model(self):
        joblib.dump({"model": self.model, "scaler": self.scaler}, self.model_path)

    def load_model(self):
        try:
            data = joblib.load(self.model_path)
            self.model = data["model"]
            self.scaler = data["scaler"]
        except Exception as e:
            print(f"WARNING: could not load ML model ({e}); using rule-based fallback.")
            self.model = None
            self.scaler = None


detector = AnomalyDetector()
