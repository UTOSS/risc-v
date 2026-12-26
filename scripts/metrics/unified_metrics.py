#!/usr/bin/env python3
"""
Unified machine-readable metrics schema (v1) for all utoss-risc-v flows.

Every flow (hardening pre-PnR/post-PnR, ECP5, DE1-SoC, CoreMark, Embench-IoT)
emits a canonical `metrics.json` with the same top-level envelope:

    {
      "schema_version": 1,
      "flow": "<flow_name>",
      "config": { ... },
      "metrics": { "<flat_scalar_kpi>": number | bool | str | null, ... },
      "hierarchy": { "<canonical.dot.path>": { "<resource>": number, ... }, ... },
      "details": { ... }
    }

`hierarchy` and `details` are optional (omitted when empty).
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Union

SCHEMA_VERSION = 1

KNOWN_FLOWS = frozenset(
    {
        "hardening_pre_pnr",
        "hardening",
        "ecp5",
        "de1-soc",
        "coremark",
        "embench",
    }
)

Scalar = Union[int, float, bool, str, None]


def _clean_number(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _clean_mapping(mapping: Mapping[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in mapping.items():
        if isinstance(v, Mapping):
            out[str(k)] = _clean_mapping(v)
        elif isinstance(v, list):
            out[str(k)] = [_clean_mapping(x) if isinstance(x, Mapping) else _clean_number(x) for x in v]
        else:
            out[str(k)] = _clean_number(v)
    return out


def build_metrics_payload(
    *,
    flow: str,
    config: Mapping[str, Any],
    metrics: Mapping[str, Scalar],
    hierarchy: Optional[Mapping[str, Mapping[str, Scalar]]] = None,
    details: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Construct a schema-v1 metrics payload."""
    if flow not in KNOWN_FLOWS:
        raise ValueError(f"Unknown flow '{flow}' (expected one of {sorted(KNOWN_FLOWS)})")

    payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "flow": flow,
        "config": _clean_mapping(config),
        "metrics": {str(k): _clean_number(v) for k, v in metrics.items()},
    }
    if hierarchy:
        payload["hierarchy"] = {
            str(node): {str(k): _clean_number(v) for k, v in vals.items()}
            for node, vals in hierarchy.items()
        }
    if details:
        payload["details"] = _clean_mapping(details)
    return payload


def validate_metrics_payload(payload: Mapping[str, Any]) -> None:
    """Raise ValueError if payload violates unified metrics schema v1."""
    if not isinstance(payload, Mapping):
        raise ValueError("Payload must be a JSON object")

    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version={payload.get('schema_version')!r} (expected {SCHEMA_VERSION})"
        )

    flow = payload.get("flow")
    if flow not in KNOWN_FLOWS:
        raise ValueError(f"Invalid flow={flow!r} (expected one of {sorted(KNOWN_FLOWS)})")

    config = payload.get("config")
    if not isinstance(config, Mapping):
        raise ValueError("'config' must be a JSON object")

    metrics = payload.get("metrics")
    if not isinstance(metrics, Mapping) or not metrics:
        raise ValueError("'metrics' must be a non-empty JSON object")
    for k, v in metrics.items():
        if not isinstance(k, str):
            raise ValueError(f"Metric key must be str, got {type(k).__name__}")
        if v is not None and not isinstance(v, (int, float, bool, str)):
            raise ValueError(f"Metric '{k}' must be scalar, got {type(v).__name__}")
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            raise ValueError(f"Metric '{k}' must be finite, got {v!r}")

    if "hierarchy" in payload:
        hier = payload["hierarchy"]
        if not isinstance(hier, Mapping):
            raise ValueError("'hierarchy' must be a JSON object")
        for node, vals in hier.items():
            if not isinstance(node, str) or not isinstance(vals, Mapping):
                raise ValueError(f"Invalid hierarchy entry for {node!r}")
            for rk, rv in vals.items():
                if rv is not None and not isinstance(rv, (int, float, bool, str)):
                    raise ValueError(f"Hierarchy metric '{node}.{rk}' must be scalar")

    if "details" in payload and not isinstance(payload["details"], Mapping):
        raise ValueError("'details' must be a JSON object")


def write_metrics_json(path: Union[str, Path], payload: Mapping[str, Any]) -> Path:
    """Validate and write a unified metrics JSON file."""
    validate_metrics_payload(payload)
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out_path


def load_metrics_json(path: Union[str, Path]) -> Dict[str, Any]:
    """Load and validate a unified metrics JSON file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_metrics_payload(data)
    return data


def flatten_metrics(
    payload: Mapping[str, Any],
    *,
    prefix: str = "",
    hierarchy_suffixes: Iterable[str] = (),
) -> Dict[str, Scalar]:
    """Flatten top-level metrics (and optional matched hierarchy leaves) into a single dict.

    Useful for building sweep CSV rows or pandas DataFrames without flow-specific parsers.
    """
    validate_metrics_payload(payload)
    pfx = f"{prefix}_" if prefix else ""
    flat: Dict[str, Scalar] = {f"{pfx}{k}": v for k, v in payload["metrics"].items()}

    hier = payload.get("hierarchy") or {}
    for suffix in hierarchy_suffixes:
        matched = None
        for node, vals in hier.items():
            if node == suffix or node.endswith(f".{suffix}"):
                matched = vals
                break
        if matched:
            for rk, rv in matched.items():
                flat[f"{pfx}{suffix}_{rk}"] = rv
    return flat
