#!/usr/bin/env python3
"""
BRUNO — Demo: Trip Planning
Demonstrates multi-tool trip planning workflow.
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   ✈️  BRUNO — Trip Planning Demo          ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain

    brain = Brain()
    await brain.initialize()

    # Simulate trip planning conversation
    exchanges = [
        "What's the weather like in Goa this weekend?",
        "Sounds good! Plan me a 3-day trip to Goa.",
        "Are there any hotels you'd recommend?",
        "Create a PDF with the itinerary",
    ]

    for user_input in exchanges:
        print(f"\n🧑 You: {user_input}")
        response = await brain.process(user_input)
        print(f"🤖 Bruno: {response.text}")
        print(f"   [intent={response.intent}, {response.elapsed:.2f}s]")

    await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())