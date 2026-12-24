"""Leakage-free preprocessing and group-level dataset splitting utilities.

Critical invariant:
All images/rows belonging to the same sample_id (or patient/subject group_column)
are kept strictly inside ONE split (train, val, or test) to prevent data leakage.
Feature scaling parameters are fit ONLY on the training split.
"""

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit


def validate_no_group_leakage(
    train_groups: np.ndarray,
    val_groups: np.ndarray,
    test_groups: np.ndarray,
) -> None:
    """Raise ValueError if any sample/patient group appears in more than one split."""
    s_train, s_val, s_test = set(train_groups), set(val_groups), set(test_groups)
    tv = s_train & s_val
    tt = s_train & s_test
    vt = s_val & s_test
    if tv or tt or vt:
        raise ValueError(
            f"Data leakage detected! Overlapping groups: train∩val={len(tv)}, "
            f"train∩test={len(tt)}, val∩test={len(vt)}."
        )


def group_split_indices(
    groups: np.ndarray,
    *,
    val_size: float = 0.15,
    test_size: float = 0.20,
    random_seed: int = 42,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Split indices strictly at the group level into (train_idx, val_idx, test_idx)."""
    unique_groups = np.unique(groups)
    if len(unique_groups) < 3:
        raise ValueError(
            f"At least 3 independent groups are required for train/val/test splitting; found {len(unique_groups)}."
        )

    n_samples = len(groups)
    all_idx = np.arange(n_samples)

    gss_test = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=random_seed)
    train_val_rel, test_idx = next(gss_test.split(all_idx, groups=groups))

    adjusted_val = val_size / max(1e-6, (1.0 - test_size))
    adjusted_val = min(0.5, max(0.1, adjusted_val))

    gss_val = GroupShuffleSplit(n_splits=1, test_size=adjusted_val, random_state=random_seed + 1)
    train_rel, val_rel = next(gss_val.split(train_val_rel, groups=groups[train_val_rel]))

    train_idx = train_val_rel[train_rel]
    val_idx = train_val_rel[val_rel]

    validate_no_group_leakage(groups[train_idx], groups[val_idx], groups[test_idx])
    return train_idx, val_idx, test_idx


def fit_scaler(df_train: pd.DataFrame, feature_columns: List[str]) -> Tuple[Dict[str, float], Dict[str, float]]:
    """Compute column means and stds strictly on the training split."""
    means: Dict[str, float] = {}
    stds: Dict[str, float] = {}
    for col in feature_columns:
        vals = pd.to_numeric(df_train[col], errors="coerce").to_numpy(dtype=np.float64)
        finite = vals[np.isfinite(vals)]
        if finite.size == 0:
            raise ValueError(f"Training feature column '{col}' contains no finite values.")
        mean_val = float(np.mean(finite))
        std_val = float(np.std(finite))
        means[col] = round(mean_val, 8)
        stds[col] = round(std_val if std_val > 1e-12 else 1.0, 8)
    return means, stds


def transform_features(
    df: pd.DataFrame,
    feature_columns: List[str],
    means: Dict[str, float],
    stds: Dict[str, float],
) -> np.ndarray:
    """Validate completeness/finiteness and apply fitted training-split standardization."""
    matrix = np.zeros((len(df), len(feature_columns)), dtype=np.float32)
    for j, col in enumerate(feature_columns):
        if col not in df.columns:
            raise ValueError(f"Required feature column '{col}' is missing from dataset.")
        vals = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
        if not np.all(np.isfinite(vals)):
            bad_count = int(np.sum(~np.isfinite(vals)))
            raise ValueError(
                f"Feature column '{col}' contains {bad_count} missing or non-finite value(s)."
            )
        std_val = stds[col] if stds[col] != 0.0 else 1.0
        matrix[:, j] = ((vals - means[col]) / std_val).astype(np.float32)
    return matrix
