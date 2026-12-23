#!/usr/bin/env python3
"""
BRUNO — Demo: Email Scheduling Conflict Detection
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   📧 BRUNO — Email Conflict Demo         ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain

    brain = Brain()
    await brain.initialize()

    exchanges = [
        "Check my emails for any meeting invitations",
        "Do I have any calendar conflicts today?",
        "Check if the 3 PM meeting conflicts with anything",
    ]

    for user_input in exchanges:
        print(f"\n🧑 You: {user_input}")
        response = await brain.process(user_input)
        print(f"🤖 Bruno: {response.text}")

    await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())