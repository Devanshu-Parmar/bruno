"""
BRUNO — Unit Converter Tool
Converts between units using the Pint library.
"""

from typing import Dict, Any

from tools.base_tool import BaseTool


class UnitConverterTool(BaseTool):
    name = "unit_converter"
    description = "Convert between units: temperature, distance, weight, volume, speed, etc."
    category = "intelligence"
    actions = {
        "convert": "Convert a value from one unit to another",
    }

    def __init__(self):
        super().__init__()
        self._ureg = None

    async def initialize(self):
        try:
            import pint
            self._ureg = pint.UnitRegistry()
            self._initialized = True
        except ImportError:
            self.logger.warning("pint not installed")

    def convert(
        self,
        value: float = 0,
        from_unit: str = "",
        to_unit: str = "",
        query: str = "",
        **kwargs,
    ) -> Dict[str, Any]:
        """Convert a value between units."""
        if query and not from_unit:
            return self._parse_and_convert(query)

        if not self._ureg:
            return self._manual_convert(value, from_unit, to_unit)

        try:
            quantity = self._ureg.Quantity(value, from_unit)
            converted = quantity.to(to_unit)

            return {
                "value": value,
                "from_unit": from_unit,
                "to_unit": to_unit,
                "result": float(converted.magnitude),
                "formatted": f"{value} {from_unit} = {converted.magnitude:.4g} {to_unit}",
            }
        except Exception as e:
            return {"error": f"Conversion error: {e}"}

    def _parse_and_convert(self, query: str) -> Dict[str, Any]:
        """Parse natural language conversion query."""
        import re
        query_lower = query.lower()

        # Pattern: "X unit to unit" or "X unit in unit"
        pattern = r'(\d+\.?\d*)\s*(\w+)\s+(?:to|in|into)\s+(\w+)'
        match = re.search(pattern, query_lower)

        if match:
            value = float(match.group(1))
            from_unit = match.group(2)
            to_unit = match.group(3)

            # Common aliases
            aliases = {
                "c": "degC", "f": "degF", "celsius": "degC", "fahrenheit": "degF",
                "km": "kilometer", "mi": "mile", "miles": "mile",
                "kg": "kilogram", "lbs": "pound", "lb": "pound", "pounds": "pound",
                "cm": "centimeter", "m": "meter", "ft": "foot", "feet": "foot",
                "inches": "inch", "in": "inch",
                "l": "liter", "litres": "liter", "liters": "liter",
                "gal": "gallon", "gallons": "gallon",
                "kph": "kph", "mph": "mph",
            }
            from_unit = aliases.get(from_unit, from_unit)
            to_unit = aliases.get(to_unit, to_unit)

            return self.convert(value, from_unit, to_unit)

        return {"error": "Could not parse conversion. Try: '100 km to miles'"}

    def _manual_convert(self, value: float, from_u: str, to_u: str) -> Dict[str, Any]:
        """Manual conversion fallback without pint."""
        conversions = {
            ("km", "miles"): lambda v: v * 0.621371,
            ("miles", "km"): lambda v: v * 1.60934,
            ("kg", "lbs"): lambda v: v * 2.20462,
            ("lbs", "kg"): lambda v: v * 0.453592,
            ("celsius", "fahrenheit"): lambda v: (v * 9 / 5) + 32,
            ("fahrenheit", "celsius"): lambda v: (v - 32) * 5 / 9,
            ("cm", "inches"): lambda v: v * 0.393701,
            ("inches", "cm"): lambda v: v * 2.54,
            ("m", "feet"): lambda v: v * 3.28084,
            ("feet", "m"): lambda v: v * 0.3048,
            ("liters", "gallons"): lambda v: v * 0.264172,
            ("gallons", "liters"): lambda v: v * 3.78541,
        }
        key = (from_u.lower(), to_u.lower())
        if key in conversions:
            result = conversions[key](value)
            return {
                "value": value, "from_unit": from_u, "to_unit": to_u,
                "result": result,
                "formatted": f"{value} {from_u} = {result:.4g} {to_u}",
            }
        return {"error": f"Unknown conversion: {from_u} to {to_u}"}