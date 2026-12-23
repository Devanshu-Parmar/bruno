"""
BRUNO — CLI Interface
Rich terminal-based command line interface.
"""

import asyncio
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.live import Live
from rich.text import Text
from rich.markdown import Markdown

from config import settings
from config.logging_config import get_logger

logger = get_logger("frontend.cli")

console = Console()


class CLI:
    """
    Rich CLI interface for BRUNO.
    Provides a beautiful terminal experience with colored output.
    """

    def __init__(self, brain=None):
        self.brain = brain
        self._running = False

    async def start(self):
        """Start the CLI interface."""
        self._running = True

        self._print_banner()
        self._print_help()

        # Greeting
        if self.brain and self.brain.llm:
            greeting = self.brain.llm.prompts.get_greeting(
                settings.BRUNO_USER_NAME
            )
            console.print(f"\n[bold green]Bruno:[/bold green] {greeting}\n")

        while self._running:
            try:
                user_input = console.input(
                    "[bold blue]You:[/bold blue] "
                ).strip()

                if not user_input:
                    continue

                # Handle special commands
                if user_input.startswith("/"):
                    await self._handle_command(user_input)
                    continue

                if user_input.lower() in ("quit", "exit", "bye"):
                    console.print(
                        "\n[bold green]Bruno:[/bold green] "
                        "Goodbye! See you later. 👋\n"
                    )
                    break

                # Process
                if self.brain:
                    with console.status("[cyan]Thinking...[/cyan]"):
                        response = await self.brain.process(user_input)

                    console.print(
                        f"[bold green]Bruno:[/bold green] {response.text}"
                    )

                    if settings.BRUNO_LOG_LEVEL == "DEBUG":
                        console.print(
                            f"  [dim](intent={response.intent}, "
                            f"conf={response.confidence:.2f}, "
                            f"{response.elapsed:.2f}s)[/dim]"
                        )
                else:
                    console.print(
                        "[yellow]Brain not connected. "
                        "Running in echo mode.[/yellow]"
                    )

                console.print()

            except KeyboardInterrupt:
                console.print("\n")
                break
            except EOFError:
                break

    async def _handle_command(self, command: str):
        """Handle slash commands."""
        parts = command.split()
        cmd = parts[0].lower()

        if cmd == "/help":
            self._print_help()
        elif cmd == "/status":
            self._print_status()
        elif cmd == "/memory":
            await self._show_memory()
        elif cmd == "/clear":
            if self.brain:
                self.brain.clear_conversation()
            console.print("[dim]Conversation cleared.[/dim]")
        elif cmd == "/tools":
            self._print_tools()
        elif cmd == "/profile":
            self._print_profile()
        else:
            console.print(f"[yellow]Unknown command: {cmd}[/yellow]")
            console.print("[dim]Type /help for available commands.[/dim]")

    def _print_banner(self):
        banner = """
[bold cyan]
    ____  ____  __  ___   ______
   / __ )/ __ \\/ / / / | / / __ \\
  / __  / /_/ / / / /  |/ / / / /
 / /_/ / _, _/ /_/ / /|  / /_/ /
/_____/_/ |_|\\____/_/ |_/\\____/
[/bold cyan]
[dim]Your Personal AI Assistant — v1.0.0[/dim]
"""
        console.print(banner)

    def _print_help(self):
        table = Table(title="Commands", show_header=True, border_style="cyan")
        table.add_column("Command", style="cyan")
        table.add_column("Description")
        table.add_row("/help", "Show this help")
        table.add_row("/status", "Show system status")
        table.add_row("/memory", "Show memory stats")
        table.add_row("/tools", "List available tools")
        table.add_row("/profile", "Show user profile")
        table.add_row("/clear", "Clear conversation")
        table.add_row("quit", "Exit BRUNO")
        console.print(table)
        console.print()

    def _print_status(self):
        if not self.brain:
            console.print("[yellow]Brain not connected.[/yellow]")
            return

        status = self.brain.get_status()
        table = Table(title="🤖 BRUNO Status", border_style="green")
        table.add_column("Component", style="cyan")
        table.add_column("Status", style="green")

        llm_status = status.get("llm", {})
        table.add_row("LLM Backend", llm_status.get("backend", "none"))
        table.add_row("LLM Model", str(llm_status.get("model", "none"))[:40])
        table.add_row("LLM Available", "✓" if llm_status.get("available") else "✗")
        table.add_row("Tools", str(len(status.get("tools", []))))
        table.add_row("Memory", "✓" if status.get("memory") else "✗")
        table.add_row("User", status.get("user", "Unknown"))

        console.print(table)

    async def _show_memory(self):
        if not self.brain or not self.brain.memory:
            console.print("[yellow]Memory not available.[/yellow]")
            return

        stats = self.brain.memory.get_stats()
        table = Table(title="🧠 Memory Stats", border_style="blue")
        table.add_column("Component", style="cyan")
        table.add_column("Value")

        st = stats.get("short_term", {})
        table.add_row("Short-term messages", str(st.get("messages", 0)))
        table.add_row("Short-term turns", str(st.get("turns", 0)))
        table.add_row("Session ID", str(st.get("session", "none")))

        lt = stats.get("long_term", {})
        for k, v in lt.items():
            table.add_row(f"Long-term: {k}", str(v))

        profile = stats.get("profile", {})
        table.add_row("Profile name", profile.get("name", "Unknown"))
        table.add_row("Total interactions", str(profile.get("interactions", 0)))

        console.print(table)

    def _print_tools(self):
        if not self.brain or not self.brain.tool_registry:
            console.print("[yellow]Tool registry not available.[/yellow]")
            return

        tools = self.brain.tool_registry.get_tool_descriptions()
        table = Table(title="🔧 Available Tools", border_style="magenta")
        table.add_column("Tool", style="cyan")
        table.add_column("Category")
        table.add_column("Actions")

        for t in tools:
            actions = ", ".join(t.get("actions", {}).keys())
            table.add_row(t["name"], t.get("category", ""), actions[:50])

        console.print(table)

    def _print_profile(self):
        if not self.brain or not self.brain.memory or not self.brain.memory.profile:
            console.print("[yellow]Profile not available.[/yellow]")
            return

        profile = self.brain.memory.profile
        console.print(Panel(
            profile.to_context_string(),
            title="👤 User Profile",
            border_style="cyan",
        ))