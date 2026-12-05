# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# names.py: names the clusters from the features where they differ most from all the data.
# ==================================================================================================
"""Names of the clusters, for any number of clusters.

Each cluster is described by the mean of each feature, in standard deviations from the mean of all
the points. The feature with the largest difference (at least MIN_SD) names the cluster, with its
phrase for a high or a low value ("often empty", "low use"). When two clusters get the same name, the
next feature is added to both (at most MAX_PARTS phrases, then a number). A cluster within MIN_SD of
the whole data in every feature gets the neutral name of the model (for example "balanced").

Profile ids are positions in the list of names, ordered by the median of one value per point (for
the usage profiles the turnover, so id 0 is the least used profile).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_SD = 0.5
MAX_PARTS = 2

Phrases = dict[str, tuple[str | None, str | None]]   # feature -> (phrase when high, phrase when low)


def deviations(d: pd.DataFrame, labels) -> pd.DataFrame:
    """Mean of each feature per cluster, in standard deviations from the mean of all the points."""
    std = d.std(ddof=0)
    std = std.where(std > 1e-9, np.nan)   # a constant feature (rounding leaves ~1e-17) says nothing
    return ((d.groupby(np.asarray(labels)).mean() - d.mean()) / std).fillna(0.0)


def _phrases(row: pd.Series, phrases: Phrases) -> list[str]:
    """Phrases of one cluster, from the feature that differs most to the least (at least MIN_SD)."""
    out = []
    for f in row.abs().sort_values(ascending=False, kind="stable").index:
        if abs(row[f]) < MIN_SD:
            break
        phrase = phrases.get(f, (None, None))[0 if row[f] > 0 else 1]
        if phrase and phrase not in out:
            out.append(phrase)
    return out


def name_clusters(d: pd.DataFrame, labels, phrases: Phrases, neutral: str,
                  order_by) -> tuple[dict[int, str], list[str]]:
    """({cluster number: name}, names ordered by the median of order_by in each cluster)."""
    labels = np.asarray(labels)
    candidates = {int(c): _phrases(row, phrases) for c, row in deviations(d, labels).iterrows()}
    depth = dict.fromkeys(candidates, 1)

    def name(c: int) -> str:
        """Name of cluster c with its first depth[c] phrases."""
        parts = candidates[c][:depth[c]]
        return ", ".join(parts) if parts else neutral

    while True:
        names = {c: name(c) for c in candidates}
        groups: dict[str, list[int]] = {}
        for c, n in names.items():
            groups.setdefault(n, []).append(c)
        clashes = [g for g in groups.values() if len(g) > 1]
        grew = False
        for g in clashes:   # same name: one more phrase for each cluster of the group
            for c in g:
                if depth[c] < min(MAX_PARTS, len(candidates[c])):
                    depth[c] += 1
                    grew = True
        if not grew:
            break
    for g in clashes:       # still the same name: number them
        for i, c in enumerate(sorted(g), start=1):
            names[c] = f"{names[c]} {i}"
    names = {c: n[0].upper() + n[1:] for c, n in names.items()}
    medians = pd.Series(np.asarray(order_by, dtype=float)).groupby(labels).median()
    order = [names[int(c)] for c in medians.sort_values(kind="stable").index]
    return names, order
