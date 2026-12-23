#!/usr/bin/env python3
"""
BRUNO — Demo: Document Creation
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   📄 BRUNO — Document Creation Demo      ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain

    brain = Brain()
    await brain.initialize()

    exchanges = [
        "Create a PDF with title 'Meeting Notes' and content 'Discussed Q4 targets. Action items: finalize budget, update roadmap.'",
        "Create a Word document about project status update",
        "Make an Excel spreadsheet for expense tracking",
    ]

    for user_input in exchanges:
        print(f"\n🧑 You: {user_input}")
        response = await brain.process(user_input)
        print(f"🤖 Bruno: {response.text}")

    await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())