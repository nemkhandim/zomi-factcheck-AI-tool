"""Logging for Zomi FactCheck.

Usage in any file:
    from .logs import get_logger
    log = get_logger("graph")
    log.info("something happened")
    log.exception("something failed")   # inside an except block: also saves the traceback

Messages go to the terminal AND to logs/zomifactcheck.log.
The log file is "rotating": when it reaches ~1 MB, it is renamed zomifactcheck.log.1
and a new one starts (max 3 old files), so it never grows forever.
"""
import logging
from logging.handlers import RotatingFileHandler

from .config import ROOT

LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "truthlens.log" # default log file name (can be changed in config.py)
FORMAT = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"

# ===============================================
# Logging setup that works in Streamlit (which re-runs the code on every click)
# ==============================================
def get_logger(name: str = "truthlens") -> logging.Logger:
    logger = logging.getLogger(f"truthlens.{name}")

    # Streamlit re-runs our code on every click. Without this check we would add
    # the same handlers again and again, and every message would be printed many times.
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(FORMAT)

    # 1) to the log file
    try:
        LOG_DIR.mkdir(exist_ok=True)
        file_handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError:
        pass  # e.g. read-only disk: keep going with terminal logging only

    # 2) to the terminal
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)

    logger.propagate = False  # don't also pass messages to the root logger (avoids duplicates)
    return logger

# ===============================================
# live progress (for the UI)
# ==============================================
import contextvars

_progress_cb = contextvars.ContextVar("progress_cb", default=None)


def set_progress_callback(cb):
    """The pipeline sets this while it runs; the UI receives each message."""
    return _progress_cb.set(cb)


def progress(message: str):
    """Report a progress step (does nothing when no one is listening)."""
    cb = _progress_cb.get()
    if cb:
        try:
            cb(message)
        except Exception:
            pass

if __name__ == "__main__":
    log = get_logger("test")
    log.info("Logging works.")
    try:
        1 / 0
    except ZeroDivisionError:
        log.exception("This is a test error (it is supposed to happen).")
    print(f"\nCheck the file: {LOG_FILE}")