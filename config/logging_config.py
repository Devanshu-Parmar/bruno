"""
BRUNO — Logging Configuration
Rich-formatted, file + console logging with rotation.
"""

import os
import sys
import logging
import logging.handlers
from pathlib import Path
from datetime import datetime


# ─── CUSTOM FORMATTER WITH COLORS (for console) ───

class BrunoConsoleFormatter(logging.Formatter):
    """Custom formatter with colors and BRUNO prefix."""

    COLORS = {
        "DEBUG": "\033[0;36m",      # Cyan
        "INFO": "\033[0;32m",       # Green
        "WARNING": "\033[0;33m",    # Yellow
        "ERROR": "\033[0;31m",      # Red
        "CRITICAL": "\033[1;31m",   # Bold Red
    }
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"

    def format(self, record):
        color = self.COLORS.get(record.levelname, self.RESET)
        
        # Timestamp
        timestamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        
        # Module name (shortened)
        module = record.name
        if "." in module:
            parts = module.split(".")
            if len(parts) > 2:
                module = f"{parts[-2]}.{parts[-1]}"
        
        # Format
        prefix = f"{self.DIM}{timestamp}{self.RESET}"
        level = f"{color}{record.levelname:<8}{self.RESET}"
        source = f"{self.DIM}[{module}]{self.RESET}"
        message = record.getMessage()

        formatted = f"{prefix} {level} {source} {message}"

        # Add exception info if present
        if record.exc_info and record.exc_info[0] is not None:
            formatted += f"\n{self._format_exception(record.exc_info)}"

        return formatted

    def _format_exception(self, exc_info):
        """Format exception with color."""
        import traceback
        lines = traceback.format_exception(*exc_info)
        return f"\033[0;31m{''.join(lines)}\033[0m"


class BrunoFileFormatter(logging.Formatter):
    """Clean formatter for log files (no colors)."""

    def format(self, record):
        timestamp = datetime.fromtimestamp(record.created).strftime(
            "%Y-%m-%d %H:%M:%S.%f"
        )[:-3]
        
        return (
            f"{timestamp} | {record.levelname:<8} | "
            f"{record.name} | {record.getMessage()}"
        )


def setup_logging(
    level: str = "INFO",
    log_dir: str = "./logs",
    log_to_file: bool = True,
    log_to_console: bool = True,
) -> logging.Logger:
    """
    Set up BRUNO's logging system.
    
    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_dir: Directory for log files
        log_to_file: Whether to write logs to file
        log_to_console: Whether to print logs to console
    
    Returns:
        Root logger for BRUNO
    """

    # ─── CREATE LOG DIRECTORY ───
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    # ─── GET/CREATE ROOT LOGGER ───
    logger = logging.getLogger("bruno")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    
    # Clear existing handlers (prevent duplicates on reload)
    logger.handlers.clear()

    # ─── CONSOLE HANDLER ───
    if log_to_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, level.upper(), logging.INFO))
        console_handler.setFormatter(BrunoConsoleFormatter())
        logger.addHandler(console_handler)

    # ─── FILE HANDLER (rotating) ───
    if log_to_file:
        # Main log file
        log_file = log_path / "bruno.log"
        file_handler = logging.handlers.RotatingFileHandler(
            filename=str(log_file),
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)  # File always captures everything
        file_handler.setFormatter(BrunoFileFormatter())
        logger.addHandler(file_handler)

        # Error-only log file
        error_file = log_path / "bruno_errors.log"
        error_handler = logging.handlers.RotatingFileHandler(
            filename=str(error_file),
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=3,
            encoding="utf-8",
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(BrunoFileFormatter())
        logger.addHandler(error_handler)

    # ─── SILENCE NOISY LIBRARIES ───
    noisy_loggers = [
        "urllib3",
        "httpx",
        "httpcore",
        "chromadb",
        "sentence_transformers",
        "transformers",
        "torch",
        "torchaudio",
        "faster_whisper",
        "piper",
        "gradio",
        "uvicorn",
        "uvicorn.access",
        "uvicorn.error",
        "watchdog",
        "apscheduler",
        "googleapiclient",
        "google",
        "PIL",
        "matplotlib",
        "numba",
        "filelock",
    ]
    
    for noisy in noisy_loggers:
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logger.info(f"Logging initialized (level={level}, dir={log_dir})")
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a child logger for a specific module.
    
    Usage:
        from config.logging_config import get_logger
        logger = get_logger(__name__)
        logger.info("Something happened")
    """
    return logging.getLogger(f"bruno.{name}")