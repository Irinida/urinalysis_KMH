"""Configurable ten-parameter dictionary loader for Roche Combur 10 variants.

Never assumes parameter names, units, result categories, or analyser equivalence.
A laboratory-confirmed dictionary JSON must be supplied for training or inference.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

TEMPLATE_PATH = Path(__file__).resolve().parent / "parameter_dictionary.template.json"


def load_parameter_dictionary(path: str | Path) -> Dict:
    """Load a parameter dictionary JSON file."""
    target = Path(path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"Parameter dictionary file not found: {target}")
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Parameter dictionary must be a JSON object.")
    return data


def validate_parameter_dictionary(dictionary: Dict) -> Tuple[bool, List[str]]:
    """Verify whether a parameter dictionary is complete and confirmed by the laboratory."""
    issues: List[str] = []

    if not dictionary.get("confirmed_by_laboratory", False):
        issues.append("Parameter dictionary is not marked confirmed_by_laboratory=true.")

    if not dictionary.get("strip_variant"):
        issues.append("strip_variant must be specified from manufacturer documentation.")

    params = dictionary.get("parameters")
    if not isinstance(params, list) or len(params) != 10:
        issues.append("Parameter dictionary must define exactly 10 reagent pad entries.")
        return False, issues

    seen_indices = set()
    seen_names = set()
    for entry in params:
        idx = entry.get("pad_index")
        name = entry.get("parameter_name")
        categories = entry.get("categories")

        if not isinstance(idx, int) or not (1 <= idx <= 10) or idx in seen_indices:
            issues.append(f"Invalid or duplicate pad_index: {idx}.")
        else:
            seen_indices.add(idx)

        if not name or not str(name).strip():
            issues.append(f"Missing parameter_name for pad_index {idx}.")
        elif str(name).strip().lower() in seen_names:
            issues.append(f"Duplicate parameter_name '{name}'.")
        else:
            seen_names.add(str(name).strip().lower())

        if not isinstance(categories, list) or len(categories) < 2:
            issues.append(
                f"Parameter '{name or idx}' must define at least 2 verified result categories."
            )

    return len(issues) == 0, issues


def get_parameter_by_pad_index(dictionary: Dict, pad_index: int) -> Optional[Dict]:
    for entry in dictionary.get("parameters", []):
        if entry.get("pad_index") == pad_index:
            return entry
    return None
