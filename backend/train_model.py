# train_model.py - Generates synthetic donation data and trains ml_model.pkl.
# Run once: python train_model.py

import numpy as np
from ml_model import AnomalyDetector

np.random.seed(42)


def generate_training_data(n_normal=920, n_anomalies=80):
    # Normal donations: realistic crowdfunding range ($10-$1000), low frequency, daytime/evening
    normal_amount = np.random.uniform(10.0, 1000.0, size=n_normal)
    normal_frequency = np.random.poisson(lam=0.7, size=n_normal)               # 0-3 per hour
    normal_hour = np.random.choice(range(6, 23), size=n_normal)                # 6am-11pm

    # Anomalies: huge amounts ($5k-$50k), micro-spam ($1-$5 with high freq), or odd hours (1-5am)
    n_high = n_anomalies // 2
    n_low = n_anomalies - n_high
    high_amounts = np.random.uniform(5000, 50000, size=n_high)
    low_amounts = np.random.uniform(1, 5, size=n_low)
    anomaly_amount = np.concatenate([high_amounts, low_amounts])
    np.random.shuffle(anomaly_amount)

    anomaly_frequency = np.random.poisson(lam=8, size=n_anomalies) + 4
    anomaly_hour = np.random.choice([0, 1, 2, 3, 4, 5, 23], size=n_anomalies)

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
