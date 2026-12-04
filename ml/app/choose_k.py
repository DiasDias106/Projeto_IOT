# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# choose_k.py: chooses the number of clusters k from the data (elbow, silhouette, stability).
# ==================================================================================================
"""Choice of k from the data, the same for every clustering model of the service.

Each k from K_MIN = 2 to ML_K_MAX is fitted on the training data and measured with:

  inertia     sum of the squared distances of the points to their centre (elbow method)
  silhouette  -1 to 1: how much closer each point is to its own cluster than to the nearest other
              one; above 0.5 the clusters are clearly separated, at 0.2 to 0.3 they overlap
  stability   mean adjusted Rand index (ARI) between the clustering of all the data and models
              fitted on bootstrap samples (points drawn with replacement): 1 = the same grouping
              every time, 0 = no better than chance
  min_share   share of the points in the smallest cluster

Rule:
  1. A k is valid when its smallest cluster has at least ML_MIN_CLUSTER_SHARE of the points (a
     smaller group is a handful of outliers, not a profile) and its stability is at least
     ML_MIN_STABILITY. When no k is that stable, the stability does not separate the values of k,
     and only the size counts; when no k passes the size either, every k is valid.
  2. When the best silhouette of the valid k reaches ML_CLEAR_SILHOUETTE, the clusters are clearly
     separated: that k ("silhouette").
  3. Otherwise the clusters overlap and the silhouette does not decide (it then favours the
     smallest k, which only splits the data in two). The elbow decides: the valid k closest to the
     point of the inertia curve farthest below the straight line between the first and the last k,
     with both axes scaled to 0..1 ("elbow"). Ties go to the smaller k.

A model is built by a factory (k, seed) -> estimator with fit, predict, labels_ and inertia_ (K-Means
here), so another clustering algorithm can be plugged in without changing the rule.
"""
from __future__ import annotations

import logging
import math
import os
from dataclasses import asdict, dataclass
from typing import Callable

import numpy as np
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

log = logging.getLogger(__name__)


def _setting(name: str, default: str) -> str:
    """A setting of .env (passed by docker-compose.yml); the default when it is not set."""
    return os.environ.get(name) or default


K_MIN = 2
K_MAX = int(_setting("ML_K_MAX", "10"))
MIN_CLUSTER_SHARE = float(_setting("ML_MIN_CLUSTER_SHARE", "0.05"))
MIN_STABILITY = float(_setting("ML_MIN_STABILITY", "0.5"))
CLEAR_SILHOUETTE = float(_setting("ML_CLEAR_SILHOUETTE", "0.5"))
SEED = 42

Factory = Callable[[int, int], object]   # (k, seed) -> model not fitted yet


def kmeans(n_init: int) -> Factory:
    """K-Means with n_init restarts (it keeps the best one)."""
    return lambda k, seed: KMeans(n_clusters=k, n_init=n_init, random_state=seed)


@dataclass
class Score:
    """Measures of one value of k."""
    k: int
    inertia: float
    silhouette: float
    stability: float | None   # None when no bootstrap was run
    min_share: float
    valid: bool = False


@dataclass
class Choice:
    """The chosen k, why, its fitted model and the measures of every k tested."""
    k: int
    reason: str               # "silhouette" or "elbow"
    algorithm: str            # name of the estimator class, e.g. "kmeans"
    elbow: int | None         # k of the elbow of the inertia curve (None: no bend)
    model: object
    scores: list[Score]

    @property
    def chosen(self) -> Score:
        """Measures of the chosen k."""
        return next(s for s in self.scores if s.k == self.k)

    def table(self) -> list[dict]:
        """One dict per k tested (for the model files, the API, the logs and MySQL)."""
        return [{**{f: (None if isinstance(v, float) and math.isnan(v) else v) for f, v in asdict(s).items()},
                 "chosen": s.k == self.k} for s in self.scores]

    def summary(self) -> dict:
        """The choice and its settings, saved with the model."""
        return {"k": self.k, "reason": self.reason, "algorithm": self.algorithm, "elbow": self.elbow,
                "k_max": self.scores[-1].k,
                "min_cluster_share": MIN_CLUSTER_SHARE, "min_stability": MIN_STABILITY,
                "clear_silhouette": CLEAR_SILHOUETTE, "scores": self.table()}


def stability(z: np.ndarray, labels: np.ndarray, k: int, factory: Factory, n_boot: int,
              seed: int = SEED) -> float:
    """Mean adjusted Rand index between `labels` and the labels given to all the points by models
    fitted on n_boot bootstrap samples. The ARI ignores the cluster numbers."""
    rng = np.random.default_rng(seed)
    scores = []
    for b in range(n_boot):
        sample = rng.choice(len(z), size=len(z), replace=True)
        model = factory(k, b).fit(z[sample])
        scores.append(adjusted_rand_score(labels, model.predict(z)))
    return float(np.mean(scores))


def silhouette(z: np.ndarray, labels: np.ndarray) -> float:
    """Silhouette of a clustering; NaN with a single cluster."""
    return float(silhouette_score(z, labels)) if len(np.unique(labels)) > 1 else math.nan


def elbow(ks: list[int], inertia: list[float]) -> int | None:
    """k of the point of the inertia curve farthest below the straight line between its first and
    last points, with both axes scaled to 0..1. None when the curve does not bend below the line."""
    if len(ks) < 3:
        return None
    x = (np.asarray(ks, float) - ks[0]) / (ks[-1] - ks[0])
    y = np.asarray(inertia, float)
    span = y.max() - y.min()
    if span <= 0:
        return None
    y = (y - y.min()) / span
    gap = y[0] + (y[-1] - y[0]) * x - y        # height of the line above the curve
    i = int(np.argmax(gap))
    return ks[i] if gap[i] > 1e-9 else None


def choose(z: np.ndarray, factory: Factory, boot_factory: Factory | None = None, n_boot: int = 100,
           sample: int | None = None, k_max: int | None = None, name: str = "") -> Choice:
    """Fits k = K_MIN..k_max (ML_K_MAX by default, at most one point less than the data), measures
    every k and chooses one with the rule of the module docstring. With more points than `sample`,
    the silhouette and the stability are measured on a random sample of that size (their cost grows
    fast with the number of points); the models are always fitted on all the points. n_boot = 0
    skips the stability."""
    k_max = min(k_max or K_MAX, len(z) - 1)
    if k_max < K_MIN:
        raise ValueError(f"{len(z)} points: not enough to cluster")
    boot_factory = boot_factory or factory
    idx = (np.random.default_rng(SEED).choice(len(z), size=sample, replace=False)
           if sample and len(z) > sample else np.arange(len(z)))
    scores, models = [], {}
    for k in range(K_MIN, k_max + 1):
        model = factory(k, SEED).fit(z)
        labels = np.asarray(model.labels_)
        scores.append(Score(k=k, inertia=float(model.inertia_), silhouette=silhouette(z[idx], labels[idx]),
                            stability=stability(z[idx], labels[idx], k, boot_factory, n_boot) if n_boot else None,
                            min_share=float(np.bincount(labels, minlength=k).min() / len(z))))
        models[k] = model

    # 1. Valid k: big enough clusters and stable enough; relaxed when no k passes
    big = [s for s in scores if s.min_share >= MIN_CLUSTER_SHARE]
    stable = [s for s in big if s.stability is None or s.stability >= MIN_STABILITY]
    valid = stable or big or scores
    if not stable:
        log.warning("%s: %s", name, f"no k reaches a stability of {MIN_STABILITY}: only the size counts" if big
                    else f"no k has every cluster with {MIN_CLUSTER_SHARE:.0%} of the points: every k is valid")
    for s in valid:
        s.valid = True

    # 2. Clearly separated clusters: the best silhouette; 3. otherwise the elbow
    el = elbow([s.k for s in scores], [s.inertia for s in scores])
    best = max(valid, key=lambda s: -1.0 if math.isnan(s.silhouette) else s.silhouette)
    if best.silhouette >= CLEAR_SILHOUETTE:
        k, reason = best.k, "silhouette"
    else:
        target = K_MIN if el is None else el
        k, reason = min(valid, key=lambda s: (abs(s.k - target), s.k)).k, "elbow"

    choice = Choice(k=k, reason=reason, algorithm=type(models[k]).__name__.lower(), elbow=el,
                    model=models[k], scores=scores)
    for s in scores:
        log.info("%s k=%d inertia=%.2f silhouette=%.3f stability=%s smallest=%.1f%%%s%s", name, s.k, s.inertia,
                 s.silhouette, "-" if s.stability is None else f"{s.stability:.2f}", 100 * s.min_share,
                 "" if s.valid else " (not valid)", "  <- chosen" if s.k == k else "")
    log.info("%s: k=%d chosen by the %s (elbow at k=%s)", name, k, reason, el)
    return choice
