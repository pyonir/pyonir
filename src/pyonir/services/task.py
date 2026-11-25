import asyncio
import logging

from typing import Any, Coroutine, TypeVar

from pyonir.services import PyonirService
from ..types import PyonirProtocol


ResultT = TypeVar("ResultT")

logger = logging.getLogger(__name__)


class PyonirTaskService(PyonirService[PyonirProtocol]):
    """Optional asyncio runtime task manager."""

    def __init__(self, pyonir_app: PyonirProtocol):
        super().__init__(pyonir_app)

        self._tasks: set[asyncio.Task[Any]] = set()

    @property
    def tasks(self) -> tuple[asyncio.Task[Any], ...]:
        return tuple(self._tasks)

    def spawn(
        self,
        coroutine: Coroutine[Any, Any, ResultT],
        *,
        name: str | None = None,
    ) -> asyncio.Task[ResultT]:
        """Schedule and manage a background task."""

        task = asyncio.create_task(
            coroutine,
            name=name,
        )

        self._tasks.add(task)
        task.add_done_callback(self._on_complete)

        return task

    def _on_complete(
        self,
        task: asyncio.Task[Any],
    ) -> None:

        self._tasks.discard(task)

        if task.cancelled():
            return

        if error := task.exception():
            logger.error(
                "Runtime task %s failed",
                task.get_name(),
                exc_info=(
                    type(error),
                    error,
                    error.__traceback__,
                ),
            )

    async def shutdown(self) -> None:

        tasks = tuple(self._tasks)

        for task in tasks:
            task.cancel()

        await asyncio.gather(
            *tasks,
            return_exceptions=True,
        )

        self._tasks.clear()