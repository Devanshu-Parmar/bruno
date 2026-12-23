#!/usr/bin/env python3
"""
BRUNO — Demo: WhatsApp Auto-Reply
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   💬 BRUNO — WhatsApp Demo               ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain

    brain = Brain()
    await brain.initialize()

    print("NOTE: WhatsApp requires Selenium + Chrome + QR code scan.\n")

    exchanges = [
        "Send a WhatsApp message to John saying I'll be 10 minutes late",
    ]

    for user_input in exchanges:
        print(f"\n🧑 You: {user_input}")
        response = await brain.process(user_input)
        print(f"🤖 Bruno: {response.text}")

    await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())