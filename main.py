#!/usr/bin/env python3
"""
BRUNO — Your Personal AI Assistant
Main entry point. Launches the selected mode.
"""

import sys
import asyncio
import argparse
import signal

from config import settings
from config.logging_config import setup_logging, get_logger


def parse_args():
    parser = argparse.ArgumentParser(
        description="BRUNO — Your Personal AI Assistant",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  voice       Full voice mode (wake word + STT + TTS)
  cli         Text-only command line interface
  dashboard   New web dashboard (FastAPI + WebSocket)
  gradio      Legacy Gradio dashboard

Examples:
  python main.py --mode voice
  python main.py --mode cli
  python main.py --mode dashboard
        """,
    )
    parser.add_argument(
        "--mode", "-m",
        choices=["voice", "cli", "dashboard", "gradio"],
        default="cli",
        help="Launch mode (default: cli)",
    )
    parser.add_argument(
        "--debug", "-d",
        action="store_true",
        help="Enable debug logging",
    )
    return parser.parse_args()


async def run_cli(brain):
    """Run BRUNO in CLI (text) mode."""
    from rich.console import Console
    from rich.panel import Panel

    console = Console()

    console.print(Panel.fit(
        "[bold cyan]🤖 BRUNO — CLI Mode[/bold cyan]\n"
        "Type your message and press Enter.\n"
        "Type [bold]'quit'[/bold] or [bold]'exit'[/bold] to stop.",
        border_style="cyan",
    ))

    # Greeting
    greeting = brain.llm.prompts.get_greeting(settings.BRUNO_USER_NAME)
    console.print(f"\n[bold green]Bruno:[/bold green] {greeting}\n")

    while True:
        try:
            user_input = console.input("[bold blue]You:[/bold blue] ").strip()

            if not user_input:
                continue

            if user_input.lower() in ("quit", "exit", "bye", "goodbye"):
                console.print("\n[bold green]Bruno:[/bold green] Goodbye! See you later.\n")
                break

            response = await brain.process(user_input)

            console.print(f"[bold green]Bruno:[/bold green] {response.text}")

            if settings.BRUNO_LOG_LEVEL == "DEBUG":
                console.print(
                    f"  [dim](intent={response.intent}, "
                    f"confidence={response.confidence:.2f}, "
                    f"elapsed={response.elapsed:.2f}s)[/dim]"
                )

            console.print()

        except KeyboardInterrupt:
            console.print("\n\n[bold green]Bruno:[/bold green] Goodbye!\n")
            break
        except EOFError:
            break


async def run_voice(brain):
    """Run BRUNO in full voice mode."""
    from voice.pipeline import VoicePipeline

    pipeline = VoicePipeline(brain=brain)

    pipeline.on_transcription(
        lambda text: print(f"\n🎤 You: {text}")
    )
    pipeline.on_response(
        lambda text, resp: print(f"🤖 Bruno: {text}\n")
    )

    await pipeline.start()


def run_dashboard():
    """Run BRUNO with new FastAPI web dashboard."""
    from frontend.dashboard import launch_dashboard
    launch_dashboard()


async def run_gradio(brain):
    """Run BRUNO with legacy Gradio dashboard."""
    try:
        from frontend.gradio_dashboard import create_dashboard

        app = create_dashboard(brain)
        app.launch(
            server_name="0.0.0.0",
            server_port=getattr(settings, 'DASHBOARD_PORT', 7860),
            share=False,
        )
    except ImportError:
        logger = get_logger("main")
        logger.error("Gradio not installed. Run: pip install gradio")
        logger.info("Falling back to CLI mode...")
        await run_cli(brain)


async def main():
    args = parse_args()

    # Setup logging
    log_level = "DEBUG" if args.debug else settings.BRUNO_LOG_LEVEL
    setup_logging(level=log_level, log_dir=str(settings.logs_dir))

    logger = get_logger("main")

    # Banner
    print("""
    ╔══════════════════════════════════════════╗
    ║                                          ║
    ║          🤖 BRUNO v1.0.0                 ║
    ║       Your Personal AI Assistant         ║
    ║                                          ║
    ╚══════════════════════════════════════════╝
    """)

    # ─── ALL OTHER MODES: Initialize Brain first ───
    from core.brain import Brain

    brain = Brain()

    # Handle shutdown signals
    def signal_handler(sig, frame):
        logger.info("Shutdown signal received")
        asyncio.ensure_future(brain.shutdown())
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Initialize
    await brain.initialize()

    # Connect memory to LLM
    if brain.memory and brain.llm:
        try:
            brain.memory.set_model_manager(brain.llm)
        except Exception:
            pass

    # Run selected mode
    try:
        if args.mode == "voice":
            await run_voice(brain)
        elif args.mode == "gradio":
            await run_gradio(brain)
        else:
            await run_cli(brain)
    finally:
        await brain.shutdown()


if __name__ == "__main__":
    args = parse_args()

    if args.mode == "dashboard":
        # Dashboard runs its own event loop — don't use asyncio.run(main())
        log_level = "DEBUG" if args.debug else settings.BRUNO_LOG_LEVEL
        setup_logging(level=log_level, log_dir=str(settings.logs_dir))

        print("""
    ╔══════════════════════════════════════════╗
    ║                                          ║
    ║          🤖 BRUNO v1.0.0                 ║
    ║       Your Personal AI Assistant         ║
    ║                                          ║
    ╚══════════════════════════════════════════╝
        """)

        run_dashboard()
    else:
        asyncio.run(main())