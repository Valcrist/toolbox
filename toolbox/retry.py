import asyncio
import time
from typing import Any, Awaitable, Callable, Type

from toolbox.utils import warn


DEFAULT_BACKOFF: Callable[[int], float] = lambda attempt: min(2**attempt, 5)


def sync_retry(
    func: Callable[..., Any],
    *args,
    retries: int = 3,
    backoff: Callable[[int], float] = DEFAULT_BACKOFF,
    retry_on: tuple[Type[Exception], ...] = (Exception,),
    should_retry_result: Callable[[Any], bool] | None = None,
    op_name: str = "operation",
    **kwargs,
) -> Any:
    """Synchronous counterpart to async_retry: call func(*args, **kwargs), retrying on
    matching exceptions or a result predicate."""
    for attempt in range(retries):
        try:
            result = func(*args, **kwargs)
        except retry_on as e:
            if (attempt + 1) >= retries:
                raise
            warn(f"{op_name}: attempt {attempt + 1}/{retries} failed: {e}")
            time.sleep(backoff(attempt))
            continue
        if (
            should_retry_result
            and should_retry_result(result)
            and (attempt + 1) < retries
        ):
            warn(f"{op_name}: retryable result on attempt {attempt + 1}/{retries}")
            time.sleep(backoff(attempt))
            continue
        return result


async def async_retry(
    func: Callable[..., Awaitable[Any]],
    *args,
    retries: int = 3,
    backoff: Callable[[int], float] = DEFAULT_BACKOFF,
    retry_on: tuple[Type[Exception], ...] = (Exception,),
    should_retry_result: Callable[[Any], bool] | None = None,
    op_name: str = "operation",
    **kwargs,
) -> Any:
    """Call func(*args, **kwargs), retrying on matching exceptions or a result predicate."""
    for attempt in range(retries):
        try:
            result = await func(*args, **kwargs)
        except retry_on as e:
            if (attempt + 1) >= retries:
                raise
            warn(f"{op_name}: attempt {attempt + 1}/{retries} failed: {e}")
            await asyncio.sleep(backoff(attempt))
            continue
        if (
            should_retry_result
            and should_retry_result(result)
            and (attempt + 1) < retries
        ):
            warn(f"{op_name}: retryable result on attempt {attempt + 1}/{retries}")
            await asyncio.sleep(backoff(attempt))
            continue
        return result
