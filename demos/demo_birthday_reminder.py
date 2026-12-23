#!/usr/bin/env python3
"""
BRUNO — Demo: Birthday Reminder
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   🎂 BRUNO — Birthday Reminder Demo      ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain

    brain = Brain()
    await brain.initialize()

    exchanges = [
        "Add Sarah's birthday on March 15, 1995",
        "When is Sarah's birthday?",
        "Any birthdays coming up?",
        "Generate a birthday wish for Sarah",
    ]

    for user_input in exchanges:
        print(f"\n🧑 You: {user_input}")
        response = await brain.process(user_input)
        print(f"🤖 Bruno: {response.text}")

    await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())