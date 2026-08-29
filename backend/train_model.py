# train_model.py - Generates synthetic donation data and trains ml_model.pkl.
# Run once: python train_model.py

import numpy as np
from ml_model import AnomalyDetector

np.random.seed(42)


def generate_training_data(n_normal=900, n_anomalies=100):
    # Normal donations: modest amounts, low frequency, daytime hours
    normal_amount = np.random.gamma(shape=3, scale=30, size=n_normal)          # ~ $10-$300
    normal_frequency = np.random.poisson(lam=1.0, size=n_normal)               # 0-3 per hour
    normal_hour = np.random.choice(range(7, 23), size=n_normal)                # 7am-11pm

    # Anomalies: huge amounts, high frequency, or odd hours (2-4am)
    anomaly_amount = np.random.choice(
        [np.random.uniform(5000, 50000), np.random.uniform(1, 5)],
        size=n_anomalies,
    )
    anomaly_frequency = np.random.poisson(lam=8, size=n_anomalies)
    anomaly_hour = np.random.choice(range(0, 24), size=n_anomalies)

    amount = np.concatenate([normal_amount, anomaly_amount])
    frequency = np.concatenate([normal_frequency, anomaly_frequency])
    hour = np.concatenate([normal_hour, anomaly_hour])

    return np.column_stack([amount, frequency, hour])


if __name__ == "__main__":
    X = generate_training_data()
    detector = AnomalyDetector()
    detector.train(X)
    detector.save_model()
    print(f"Model trained on {len(X)} samples and saved to {detector.model_path}")
