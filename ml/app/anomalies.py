# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# anomalies.py: flags the stations that behave unlike the others (Isolation Forest).
# ==================================================================================================
"""Anomalous stations (an addition to the notebooks).

Isolation Forest on the usage and operation features of the current window, scaled with the saved
scalers. Stations that behave unlike any other are flagged for the operators instead of distorting
the profiles.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

SEED = 42
ANOMALY_SHARE = 0.05      # expected share of anomalous stations (about 4 of 83)
N_ESTIMATORS = 300


def detect(z: np.ndarray, index: pd.Index) -> tuple[pd.Series, pd.Series]:
    """(anomaly score per station, higher = more unusual; True for the flagged stations)."""
    forest = IsolationForest(n_estimators=N_ESTIMATORS, contamination=ANOMALY_SHARE, random_state=SEED).fit(z)
    # score_samples is lower for unusual stations, so it is negated; predict() gives -1 for the flagged ones
    return (pd.Series(-forest.score_samples(z), index=index),
            pd.Series(forest.predict(z) == -1, index=index))
