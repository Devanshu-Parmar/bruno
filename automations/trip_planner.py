"""
BRUNO — Trip Planning Workflow
End-to-end trip planning automation.
"""

from typing import Dict, Any
from automations.workflows import Workflow
from config.logging_config import get_logger

logger = get_logger("automations.trip_planner")


def create_trip_workflow(
    destination: str,
    days: int = 3,
    check_weather: bool = True,
    check_calendar: bool = True,
    create_itinerary: bool = True,
) -> Workflow:
    """Create a trip planning workflow."""
    steps = []

    if check_weather:
        steps.append({
            "name": f"Check weather in {destination}",
            "tool": "weather",
            "action": "get_forecast",
            "params": {"city": destination, "days": days},
            "output_key": "weather",
        })

    if check_calendar:
        steps.append({
            "name": "Check calendar availability",
            "tool": "calendar",
            "action": "list_events",
            "params": {"days": days + 2},
            "output_key": "calendar",
        })

    if create_itinerary:
        steps.append({
            "name": f"Create {days}-day itinerary",
            "tool": "itinerary",
            "action": "create_itinerary",
            "params": {
                "destination": destination,
                "days": days,
            },
            "output_key": "itinerary",
        })

    steps.append({
        "name": "Search hotels",
        "tool": "hotel",
        "action": "search_hotels",
        "params": {"destination": destination},
        "output_key": "hotels",
    })

    return Workflow(
        name=f"Trip to {destination}",
        description=f"Plan a {days}-day trip to {destination}",
        steps=steps,
    )