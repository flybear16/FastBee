"""Spring's ``@Transactional(rollbackFor = Exception.class)`` for the 46 write
sequences that touch several tables (scene -> sceneDevice -> script, job ->
quartz, role -> roleMenu/roleDept, user -> userRole/userPost).

The decorator opens the thread-bound transaction of ``fastbee.db.engine`` —
joining an outer one when the caller already opened it, Spring's REQUIRED
propagation — and any exception rolls everything back.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

from fastbee.db import engine as db


def transactional(func: Callable) -> Callable:
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any):
        with db.transaction():
            return func(*args, **kwargs)

    return wrapper
