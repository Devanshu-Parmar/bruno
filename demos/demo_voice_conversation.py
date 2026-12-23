#!/usr/bin/env python3
"""
BRUNO — Demo: Voice Conversation
Demonstrates the full voice pipeline.
"""

import asyncio
import sys
sys.path.insert(0, ".")

from config.logging_config import setup_logging


async def main():
    setup_logging(level="INFO")

    print("\n╔══════════════════════════════════════════╗")
    print("║   🎤 BRUNO — Voice Conversation Demo     ║")
    print("╚══════════════════════════════════════════╝\n")

    from core.brain import Brain
    from voice.pipeline import VoicePipeline

    brain = Brain()
    await brain.initialize()

    pipeline = VoicePipeline(brain=brain)

    pipeline.on_wake_word(lambda: print("\n🔔 Wake word detected!"))
    pipeline.on_transcription(lambda t: print(f"🎤 You: {t}"))
    pipeline.on_response(lambda t, r: print(f"🤖 Bruno: {t}"))

    print("Say 'Hey Bruno' to start talking...")
    print("Press Ctrl+C to stop.\n")

    try:
        await pipeline.start()
    except KeyboardInterrupt:
        print("\nStopping...")
        await pipeline.shutdown()
        await brain.shutdown()


if __name__ == "__main__":
    asyncio.run(main())