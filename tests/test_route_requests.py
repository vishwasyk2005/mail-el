"""Route retries share work; cancellation and failures cannot exhaust capacity."""
import asyncio
import threading

import pytest

from backend.services.route_requests import RouteBusy, RouteRequests


@pytest.mark.asyncio
async def test_duplicate_requests_compute_and_persist_once_then_later_request_is_new():
    requests = RouteRequests()
    started, finish = asyncio.Event(), asyncio.Event()
    calculations, saved = [], []

    async def calculate_and_save():
        calculations.append(1)
        started.set()
        await finish.wait()
        result = {'id': f'mission-{len(calculations)}'}
        saved.append(result)
        return result

    first = asyncio.create_task(requests.run('same-request', calculate_and_save))
    await started.wait()
    retry = asyncio.create_task(requests.run('same-request', calculate_and_save))
    await asyncio.sleep(0)
    finish.set()
    first_result, retry_result = await asyncio.gather(first, retry)
    assert first_result is retry_result
    assert len(calculations) == len(saved) == 1

    later_result = await requests.run('same-request', calculate_and_save)
    assert later_result['id'] != first_result['id']
    assert len(calculations) == len(saved) == 2


@pytest.mark.asyncio
async def test_cancelled_waiter_does_not_cancel_shared_calculation_or_release_capacity_early():
    requests = RouteRequests()
    started, finish = asyncio.Event(), asyncio.Event()
    calls = []

    async def calculate():
        calls.append(1)
        started.set()
        await finish.wait()
        return {'id': 'survived-disconnection'}

    disconnected = asyncio.create_task(requests.run('same-request', calculate))
    await started.wait()
    retry = asyncio.create_task(requests.run('same-request', calculate))
    await asyncio.sleep(0)
    disconnected.cancel()
    with pytest.raises(asyncio.CancelledError):
        await disconnected
    with pytest.raises(RouteBusy):
        await requests.run('different-request', calculate)
    assert not retry.done()
    finish.set()
    assert await retry == {'id': 'survived-disconnection'}
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_different_route_is_rejected_without_starting_or_queueing_more_work():
    requests = RouteRequests()
    started, finish = asyncio.Event(), asyncio.Event()
    competing_calls = []

    async def first_calculation():
        started.set()
        await finish.wait()

    async def competing_calculation():
        competing_calls.append(1)

    first = asyncio.create_task(requests.run('first', first_calculation))
    await started.wait()
    with pytest.raises(RouteBusy, match='Another route'):
        await requests.run('second', competing_calculation)
    assert not competing_calls
    finish.set()
    await first
    await requests.run('second', competing_calculation)
    assert competing_calls == [1]


@pytest.mark.asyncio
async def test_shared_failure_reaches_waiters_and_releases_capacity_for_retry():
    requests = RouteRequests()
    started, finish = asyncio.Event(), asyncio.Event()
    failure = ValueError('No navigable connection')
    calls = []

    async def failing_calculation():
        calls.append(1)
        started.set()
        await finish.wait()
        raise failure

    first = asyncio.create_task(requests.run('same-request', failing_calculation))
    await started.wait()
    retry = asyncio.create_task(requests.run('same-request', failing_calculation))
    await asyncio.sleep(0)
    finish.set()
    results = await asyncio.gather(first, retry, return_exceptions=True)
    assert results == [failure, failure]
    assert calls == [1]

    async def successful_calculation():
        return 'new calculation succeeded'

    assert await requests.run('same-request', successful_calculation) == 'new calculation succeeded'


def test_capacity_is_shared_across_event_loops_without_awaiting_a_foreign_task():
    requests = RouteRequests()
    started, finish = threading.Event(), threading.Event()
    failures = []

    async def blocked_calculation():
        started.set()
        await asyncio.to_thread(finish.wait)

    def other_loop():
        try:
            asyncio.run(requests.run('same-request', blocked_calculation))
        except BaseException as exc:
            failures.append(exc)

    worker = threading.Thread(target=other_loop)
    worker.start()
    try:
        assert started.wait(5), 'The first event loop did not start its calculation.'

        async def another_calculation():
            return 'second loop'

        with pytest.raises(RouteBusy):
            asyncio.run(requests.run('same-request', another_calculation))
    finally:
        finish.set()
        worker.join(5)
    assert not worker.is_alive()
    assert failures == []
    assert asyncio.run(requests.run('same-request', another_calculation)) == 'second loop'
