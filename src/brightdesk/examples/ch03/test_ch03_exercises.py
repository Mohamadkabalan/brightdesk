# Exercise 3.1
import pytest
from brightdesk.examples.ch03.ch03_exercises import classify_status
from brightdesk.examples.ch03.ch03_async_client import AsyncBrightdeskClient
from brightdesk.examples.ch03.ch03_exercises import classify_status, fetch_full_tickets
import pytest
from brightdesk.examples.ch03.ch03_async_client import AsyncBrightdeskClient
from brightdesk.examples.ch03.ch03_exercises import classify_status, fetch_full_tickets
from brightdesk.examples.ch03.ch03_fake_api import FakeBrightdeskAPI


async def no_sleep(seconds: float) -> None:
    return None

@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, "ok"),
        (201, "ok"),
        (204, "ok"),
        (400, "fix"),
        (401, "fix"),
        (404, "fix"),
        (408, "retry"),
        (422, "fix"),
        (429, "retry"),
        (500, "retry"),
        (503, "retry"),
        (304, "fix"),
    ],
)
def test_classify_status(status: int, expected: str) -> None:
    assert classify_status(status) == expected

# Exercise 3.5
async def test_fetch_full_tickets() -> None:
    api = FakeBrightdeskAPI(latency_s=0.001)
    async with AsyncBrightdeskClient(
        "sk-test-123", transport=api.async_transport(), sleep=no_sleep
    ) as client:
        tickets = await fetch_full_tickets(client)
    assert len(tickets) == 20
    assert tickets[0].body.startswith("Hi, I just noticed")


async def test_fetch_full_tickets_deadline() -> None:
    api = FakeBrightdeskAPI(latency_s=1.0)
    async with AsyncBrightdeskClient(
        "sk-test-123", transport=api.async_transport(), sleep=no_sleep
    ) as client:
        with pytest.raises(TimeoutError):
            await fetch_full_tickets(client, deadline_s=0.05)
