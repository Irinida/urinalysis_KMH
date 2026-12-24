"""Training configuration for XGBoost urinalysis parameter classifiers."""

from dataclasses import asdict, dataclass, field
from typing import Dict, List

from ml.prediction.predictor import DELTA_FEATURE_COLUMNS, REQUIRED_FEATURE_COLUMNS


@dataclass
class TrainingConfig:
    """Configuration controlling leakage-free group splitting and XGBoost training."""

    model_version: str = "xgb-0.1.0"
    group_column: str = "sample_id"
    label_column: str = "label"
    pad_index_column: str = "pad_index"
    parameter_column: str = "parameter_name"

    include_delta_features: bool = True
    val_size: float = 0.15
    test_size: float = 0.20
    random_seed: int = 42

    # Explicitly false until formal probability calibration is performed and verified
    confidence_calibrated: bool = False

    xgb_params: Dict = field(
        default_factory=lambda: {
            "n_estimators": 200,
            "max_depth": 4,
            "learning_rate": 0.08,
            "subsample": 0.85,
            "colsample_bytree": 0.85,
            "eval_metric": "mlogloss",
            "random_state": 42,
        }
    )

    @property
    def feature_columns(self) -> List[str]:
        if self.include_delta_features:
            return list(REQUIRED_FEATURE_COLUMNS) + list(DELTA_FEATURE_COLUMNS)
        return list(REQUIRED_FEATURE_COLUMNS)

    def to_dict(self) -> Dict:
        return asdict(self)
