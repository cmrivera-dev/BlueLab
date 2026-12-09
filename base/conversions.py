# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""Validated, declarative measurement conversions."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from math import log


CONVERSION_TYPES = {"linear", "steinhart_hart"}


def build_conversion(
    kind: str,
    parameters: Mapping[str, float],
) -> Callable[[float], float]:
    """Build a conversion function from TOML-safe numeric parameters."""
    if kind == "linear":
        _require_parameters(kind, parameters, {"slope"})
        _reject_unknown_parameters(kind, parameters, {"slope", "offset"})
        slope = float(parameters["slope"])
        offset = float(parameters.get("offset", 0.0))
        return lambda value: slope * value + offset

    if kind == "steinhart_hart":
        required = {"a", "b", "c"}
        _require_parameters(kind, parameters, required)
        _reject_unknown_parameters(kind, parameters, required)
        a = float(parameters["a"])
        b = float(parameters["b"])
        c = float(parameters["c"])

        def resistance_to_celsius(resistance: float) -> float:
            if resistance <= 0:
                raise ValueError("Steinhart-Hart resistance must be positive")
            log_resistance = log(resistance)
            kelvin = 1 / (a + b * log_resistance + c * log_resistance**3)
            return kelvin - 273.15

        return resistance_to_celsius

    supported = ", ".join(sorted(CONVERSION_TYPES))
    raise ValueError(f"Unknown conversion type '{kind}'. Supported: {supported}")


def _require_parameters(
    kind: str,
    parameters: Mapping[str, float],
    required: set[str],
) -> None:
    missing = required.difference(parameters)
    if missing:
        names = ", ".join(sorted(missing))
        raise ValueError(f"Conversion '{kind}' requires: {names}")


def _reject_unknown_parameters(
    kind: str,
    parameters: Mapping[str, float],
    allowed: set[str],
) -> None:
    unknown = set(parameters).difference(allowed)
    if unknown:
        names = ", ".join(sorted(unknown))
        raise ValueError(f"Conversion '{kind}' does not support: {names}")
