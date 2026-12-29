"""CLI trainer generating the held-out evaluated Isolation Forest v2 artifact."""

import json

from .detector_v2 import AnomalyDetectorV2


def main() -> None:
    detector = AnomalyDetectorV2()
    metrics = detector.train_and_evaluate()
    saved_to = detector.save()
    print(f"Saved ML v2 artifact ({detector.model_version}) to {saved_to}")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
