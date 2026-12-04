# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tests/test_choose_k.py: the choice of k and the names of the clusters, on synthetic data.
# ==================================================================================================
"""The rule of choose_k.py on data with a known number of groups, and the naming of names.py."""
import numpy as np
import pandas as pd
import pytest
from sklearn.datasets import make_blobs

from app import choose_k, names


def _blobs(k: int, n: int = 600, std: float = 0.4, seed: int = 0) -> np.ndarray:
    """n points in k well separated groups."""
    z, _ = make_blobs(n_samples=n, centers=k, cluster_std=std, center_box=(-20, 20), random_state=seed)
    return z


@pytest.mark.parametrize("k", [3, 6, 10])
def test_clearly_separated_groups_are_found(k):
    """k well separated groups: the best silhouette finds them, even at the top of the range."""
    choice = choose_k.choose(_blobs(k), choose_k.kmeans(10), n_boot=10, k_max=10)
    assert choice.k == k and choice.reason == "silhouette"
    assert [s["k"] for s in choice.table()] == list(range(2, 11))
    assert sum(s["chosen"] for s in choice.table()) == 1


def test_a_handful_of_points_is_not_a_profile():
    """Three groups of 100 points and one of 4: the k that isolate the 4 points are not valid,
    although k = 4 has the best silhouette."""
    z, _ = make_blobs(n_samples=[100, 100, 100, 4], centers=[[0, 0], [10, 0], [0, 10], [10, 10]],
                      cluster_std=0.5, random_state=0)
    choice = choose_k.choose(z, choose_k.kmeans(10), n_boot=0, k_max=6)
    assert max(choice.scores, key=lambda s: s.silhouette).k == 4
    assert choice.k == 3 and choice.reason == "silhouette"
    assert not any(s.valid for s in choice.scores if s.min_share < choose_k.MIN_CLUSTER_SHARE)


def test_overlapping_groups_use_the_elbow():
    """Four groups that overlap (silhouette under 0.5): the elbow finds the four."""
    z, _ = make_blobs(n_samples=800, centers=[[0, 0], [6, 0], [0, 6], [6, 6]], cluster_std=2.0, random_state=0)
    choice = choose_k.choose(z, choose_k.kmeans(10), n_boot=0, k_max=10)
    assert max(s.silhouette for s in choice.scores) < choose_k.CLEAR_SILHOUETTE
    assert choice.k == 4 and choice.reason == "elbow" and choice.elbow == 4


def test_elbow_of_an_inertia_curve():
    """The elbow is the point farthest below the line between the first and the last k."""
    assert choose_k.elbow([2, 3, 4, 5, 6, 7], [100, 50, 20, 18, 16, 14]) == 4
    assert choose_k.elbow([2, 3, 4, 5], [40, 30, 20, 10]) is None      # a straight line: no elbow


def test_too_few_points():
    """Two points cannot be split into two clusters and compared with a third."""
    with pytest.raises(ValueError):
        choose_k.choose(np.zeros((2, 2)), choose_k.kmeans(1), n_boot=0)


PHRASES = {"use": ("high demand", "low use"), "casual": ("casual users", "members"),
           "empty": ("often empty", "rarely empty")}


def test_clusters_are_named_by_their_largest_difference():
    """The feature that differs most names a cluster; a cluster close to the mean is neutral."""
    d = pd.DataFrame({"use": [5.0, 5, 5, 1, 1, 1, 3, 3, 3, 3, 3, 3],
                      "casual": [0.6, 0.6, 0.6, 0.4, 0.4, 0.4, 0.2, 0.8, 0.3, 0.7, 0.4, 0.6],
                      "empty": [0.0, 0, 0, 0.6, 0.6, 0.6, 0, 0.6, 0.1, 0.5, 0.2, 0.4]})
    labels = [0] * 3 + [1] * 3 + [2] * 6
    got, order = names.name_clusters(d, labels, PHRASES, "average use", d["use"])
    assert got == {0: "High demand", 1: "Low use", 2: "Average use"}
    assert order == ["Low use", "Average use", "High demand"]          # ids follow the use


def test_same_name_adds_the_next_feature():
    """Two clusters with the same largest difference get their next feature too."""
    d = pd.DataFrame({"use": [9.0, 9, 9, 9, 1, 1, 1, 1, 1, 1],
                      "casual": [0.75, 0.75, 0.25, 0.25, 0.1, 0.9, 0.2, 0.8, 0.3, 0.7],
                      "empty": [0.3] * 10})
    labels = [0, 0, 1, 1, 2, 2, 2, 2, 2, 2]
    got, _ = names.name_clusters(d, labels, PHRASES, "average use", d["use"])
    assert got == {0: "High demand, casual users", 1: "High demand, members", 2: "Low use"}
