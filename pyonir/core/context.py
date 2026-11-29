from __future__ import annotations

from contextvars import ContextVar


_current_app: ContextVar[Pyonir | None] = ContextVar("pyonir_app", default=None)


def get_current_app() -> Pyonir:
    app = _current_app.get()

    if app is None:
        raise RuntimeError(
            "No active Pyonir application context"
        )

    return app

def set_current_app(app: Pyonir):
    _current_app.set(app)