import logging
import sys


def configure_logging():
    root = logging.getLogger()

    root.setLevel(logging.INFO)

    # Ensure a console handler exists.
    if not any(
        isinstance(handler, logging.StreamHandler)
        for handler in root.handlers
    ):
        handler = logging.StreamHandler(sys.stdout)

        handler.setLevel(logging.INFO)

        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-8s | "
                "%(name)s | %(message)s"
            )
        )

        root.addHandler(handler)

    # Configure application logger.
    logger = logging.getLogger("pyonir")
    logger.setLevel(logging.INFO)
    logger.disabled = False
    logger.propagate = True

    return logger