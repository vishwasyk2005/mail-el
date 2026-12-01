"""The public route endpoint shares retries and preserves busy/validation errors."""
import asyncio
import threading

import pytest
from fastapi.testclient import TestClient
from backend import main
from backend.schemas import RouteRequest
from backend.services.route_requests import RouteBusy, RouteRequests


def test_busy_route_has_retry_header_and_clear_reason(monkeypatch):
    class BusyRequests:
        async def run(self, key, compute):
            raise RouteBusy()
    monkeypatch.setattr(main, 'route_requests', BusyRequests())
    response = TestClient(main.app).post('/api/routes/optimize', json={
        'origin_id': 'mangaluru', 'destination_id': 'kolkata'})
    assert response.status_code == 429
    assert response.headers['Retry-After'] == '10'
    assert 'Another route' in response.json()['detail']


@pytest.mark.asyncio
async def test_endpoint_retries_share_calculation_and_save_once(monkeypatch):
    started, finish = threading.Event(), threading.Event()
    calculations, saves = [], []
    monkeypatch.setattr(main, 'route_requests', RouteRequests())
    def calculate(request):
        calculations.append(request)
        started.set()
        if not finish.wait(5):
            raise TimeoutError('Test did not release the calculation')
        return {'id': 'shared-route', 'type': 'route'}
    async def save(result):
        saves.append(result)
        return result
    monkeypatch.setattr(main, 'route_workflow', calculate)
    monkeypatch.setattr(main, 'persist_and_publish', save)
    request = RouteRequest(origin_id='mangaluru', destination_id='kolkata')
    first = asyncio.create_task(main.route_endpoint(request))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        retry = asyncio.create_task(main.route_endpoint(request))
        await asyncio.sleep(0)
        finish.set()
        original, repeated = await asyncio.gather(first, retry)
        assert original is repeated
        assert len(calculations) == len(saves) == 1
    finally:
        finish.set()
        await asyncio.gather(first, return_exceptions=True)
