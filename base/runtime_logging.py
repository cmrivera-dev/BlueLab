# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

"""Runtime logging shared by Python-defined and TUI-driven servers."""

from __future__ import annotations

import atexit
import faulthandler
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path


_fault_stream = None
_exit_registered = False


def configure_runtime_logging(log_directory: Path) -> Path:
    """Write runtime diagnostics to a bounded log file and return its path."""
    global _exit_registered, _fault_stream
    log_directory.mkdir(parents=True, exist_ok=True)
    log_path = log_directory / "bluelab.log"
    root_logger = logging.getLogger()

    resolved = log_path.resolve()
    already_configured = any(
        isinstance(handler, RotatingFileHandler)
        and Path(handler.baseFilename).resolve() == resolved
        for handler in root_logger.handlers
    )
    if not already_configured:
        handler = RotatingFileHandler(
            log_path,
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s [%(threadName)s] %(message)s"
            )
        )
        root_logger.addHandler(handler)
        root_logger.setLevel(logging.INFO)

    def log_exception(exception_type, exception, traceback) -> None:
        if issubclass(exception_type, KeyboardInterrupt):
            sys.__excepthook__(exception_type, exception, traceback)
            return
        logging.getLogger("bluelab.runtime").critical(
            "Unhandled exception",
            exc_info=(exception_type, exception, traceback),
        )
        sys.__excepthook__(exception_type, exception, traceback)

    def log_thread_exception(args: threading.ExceptHookArgs) -> None:
        logging.getLogger("bluelab.runtime").critical(
            "Unhandled thread exception",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = log_exception
    threading.excepthook = log_thread_exception

    if _fault_stream is None:
        fault_path = log_directory / "bluelab-fault.log"
        _fault_stream = fault_path.open("a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_fault_stream, all_threads=True)

    if not _exit_registered:
        atexit.register(
            logging.getLogger("bluelab.runtime").info,
            "Python process exiting",
        )
        _exit_registered = True

    logging.getLogger("bluelab.runtime").info(
        "Runtime logging initialized; process id=%s",
        os.getpid(),
    )
    return log_path

