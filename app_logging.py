"""Private rotating diagnostics without request bodies or credential values."""

import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


class PrivateRotatingHandler(RotatingFileHandler):

    def emit(self, record):
        try:
            super().emit(record)
        finally:
            # Closing between records also lets Windows rotate, back up and
            # remove temporary test directories without locked log handles.
            if self.stream:
                self.stream.close()
                self.stream = None

    def _open(self):
        fd = os.open(self.baseFilename, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 384)
        if os.name != "nt":
            os.chmod(self.baseFilename, 384)
        return os.fdopen(fd, self.mode, encoding=self.encoding, errors=self.errors)


class RedactingFormatter(logging.Formatter):

    def format(self, record):
        result = super().format(record)
        engine = sys.modules.get("audio_engine")
        for key in getattr(engine, "KEYS", []):
            secret = key.get("secret", "")
            if secret:
                result = result.replace(secret, "[REDACTED]")
        return re.sub(
            "(?i)(AIza[\\w-]{20,}|sk-[\\w-]{20,}|(?:api[_-]?key|token|authorization)=)[^\\s&\\\"\\']*",
            "[REDACTED]",
            result,
        )


def configure(data):
    logger = logging.getLogger("activity_studio")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    folder = Path(data) / "logs"
    if folder.is_symlink() or (folder / "studio.log").is_symlink():
        raise OSError("Linked diagnostic storage is not supported")
    folder.mkdir(mode=448, parents=True, exist_ok=True)
    if os.name != "nt":
        folder.chmod(448)
    target = (folder / "studio.log").resolve()
    for handler in list(logger.handlers):
        if isinstance(handler, PrivateRotatingHandler) and handler.baseFilename != str(target):
            logger.removeHandler(handler)
            handler.close()
    if not any(
        (getattr(h, "baseFilename", None) == str(target.resolve()) for h in logger.handlers)
    ):
        handler = PrivateRotatingHandler(
            target, maxBytes=5 * 1024**2, backupCount=5, encoding="utf-8", delay=True
        )
        handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    return logger
