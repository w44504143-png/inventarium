"""Explicit inventory-unit conversions used by deterministic decision rules."""
import re


class UnitConverter:
    """Convert demand to inventory labels without guessing density or packaging."""

    _ALIASES = {
        "label": "label", "labels": "label", "标签": "label",
        "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece",
        "件": "piece", "个": "piece",
        "ml": "ml", "毫升": "ml", "l": "l", "升": "l",
        "g": "g", "克": "g", "kg": "kg", "千克": "kg",
    }
    _PACKAGING = re.compile(
        r"(?P<count>\d+(?:\.\d+)?)\s*(?:x|×)\s*(?P<size>\d+(?:\.\d+)?)\s*(?P<unit>ml|l|g|kg)\b"
        r"|(?P<size_only>\d+(?:\.\d+)?)\s*(?P<unit_only>ml|l|g|kg)\b",
        re.IGNORECASE,
    )

    @classmethod
    def normalize(cls, unit):
        return cls._ALIASES.get(str(unit).strip().lower())

    @classmethod
    def label_quantity(cls, quantity, unit, packaging, pieces_per_label=1, labels_per_unit=1):
        """Return labels needed for *quantity*, or ``None`` when no explicit rule exists."""
        normalized = cls.normalize(unit)
        if normalized == "label":
            return float(quantity)
        pieces_per_label = float(pieces_per_label or 1)
        labels_per_unit = float(labels_per_unit or 1)
        if normalized == "piece":
            return float(quantity) * labels_per_unit / pieces_per_label
        match = cls._PACKAGING.search(str(packaging or ""))
        if not match or normalized not in {"ml", "l", "g", "kg"}:
            return None
        count = float(match.group("count") or 1)
        size = float(match.group("size") or match.group("size_only"))
        package_unit = cls.normalize(match.group("unit") or match.group("unit_only"))
        dimensions = ({"ml", "l"}, {"g", "kg"})
        if not any(normalized in group and package_unit in group for group in dimensions):
            return None
        factors = {"ml": 1.0, "l": 1000.0, "g": 1.0, "kg": 1000.0}
        demand_base = float(quantity) * factors[normalized]
        per_label_base = count * size * factors[package_unit]
        return demand_base / per_label_base if per_label_base > 0 else None

    @classmethod
    def can_convert(cls, unit, packaging, pieces_per_label=1, labels_per_unit=1):
        return cls.label_quantity(1, unit, packaging, pieces_per_label, labels_per_unit) is not None

    @classmethod
    def convert(cls, quantity, unit, packaging, pieces_per_label=1, labels_per_unit=1):
        converted = cls.label_quantity(quantity, unit, packaging, pieces_per_label, labels_per_unit)
        if converted is None:
            raise ValueError(f"No explicit conversion from {unit} to inventory labels")
        return converted
