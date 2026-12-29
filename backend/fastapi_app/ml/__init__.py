"""CrowdShield AI Machine Learning and Graph Risk Intelligence package (Phase 8)."""

from .detector_v2 import MODEL_VERSION, AnomalyDetectorV2, detector_v2
from .features import FEATURE_NAMES, AnomalyFeatureInput, build_feature_dataframe, build_feature_vector
from .graph_analyzer import analyze_campaign_network

__all__ = [
    "AnomalyDetectorV2",
    "AnomalyFeatureInput",
    "FEATURE_NAMES",
    "MODEL_VERSION",
    "analyze_campaign_network",
    "build_feature_dataframe",
    "build_feature_vector",
    "detector_v2",
]
