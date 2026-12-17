import assert from 'node:assert/strict';
import {afterEach, test} from 'node:test';
import {api} from './types.ts';

const originalFetch = globalThis.fetch;
const originalSetTimeout = globalThis.setTimeout;
afterEach(() => { globalThis.fetch = originalFetch; globalThis.setTimeout = originalSetTimeout; });

test('route requests preserve the same-origin production-compatible API URL and payload', async () => {
  const payload = {origin_id: 'mumbai', destination_id: 'kolkata', speed_knots: 12};
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/routes/optimize');
    assert.equal(options.method, 'POST');
    assert.equal(options.headers['Content-Type'], 'application/json');
    assert.deepEqual(JSON.parse(options.body), payload);
    assert.ok(options.signal instanceof AbortSignal);
    return Response.json({id: 'route-ok', savings: {fuel_t: 0}});
  };
  assert.deepEqual(await api('routes/optimize', payload), {id: 'route-ok', savings: {fuel_t: 0}});
});

test('vessel comparison makes one same-speed request with time for all searches', async () => {
  const payload={origin_id:'mangaluru',destination_id:'kochi',speed_knots:12};
  globalThis.setTimeout=(_,ms)=>{assert.ok(ms>=3*210_000 && ms<660_000); return 0;};
  globalThis.fetch=async(url,options)=>{
    assert.equal(url,'/api/routes/compare-vessels');
    assert.deepEqual(JSON.parse(options.body),payload);
    return Response.json({routes:[1,2,3]});
  };
  assert.deepEqual(await api('routes/compare-vessels',payload),{routes:[1,2,3]});
});

test('unsupported routes retain the backend explanation', async () => {
  globalThis.fetch = async () => Response.json({detail: 'The downloaded routing coastline covers the Indian Ocean region only.'}, {status: 422});
  await assert.rejects(api('routes/optimize', {}), /Indian Ocean region only/);
});

test('structured validation explains which voyage settings need correction', async () => {
  globalThis.fetch = async () => Response.json({detail: [
    {loc: ['body', 'speed_knots'], msg: 'Input should be greater than or equal to 4'},
    {loc: ['body', 'destination_id'], msg: 'Field required'},
  ]}, {status: 422});
  await assert.rejects(api('routes/optimize', {}), error => {
    assert.match(error.message, /Cruise speed: Input should be greater than or equal to 4/);
    assert.match(error.message, /Arrival port: Field required/);
    return true;
  });
});

test('an HTML proxy disconnect does not become a generic or leaked server error', async () => {
  globalThis.fetch = async () => new Response('<html>private internal traceback</html>', {status: 502});
  await assert.rejects(api('routes/optimize', {}), error => {
    assert.match(error.message, /backend connection was interrupted/i);
    assert.doesNotMatch(error.message, /private internal traceback/);
    return true;
  });
});

test('proxy timeout and busy responses give distinct actionable explanations', async () => {
  globalThis.fetch = async () => new Response('Gateway timeout', {status: 504});
  await assert.rejects(api('routes/optimize', {}), /calculation timed out/i);
  globalThis.fetch = async () => Response.json({detail: 'Another route is being calculated. Please wait.'}, {status: 503});
  await assert.rejects(api('routes/optimize', {}), /Another route is being calculated/);
});

test('a stopped backend gives a connection explanation', async () => {
  globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); };
  await assert.rejects(api('bootstrap'), /Cannot reach the backend/);
});

test('long route requests abort before the extended rewrite proxy deadline', async () => {
  globalThis.setTimeout = (callback, milliseconds) => {
    assert.ok(milliseconds >= 210_000 && milliseconds < 240_000);
    callback();
    return 0;
  };
  globalThis.fetch = async (_url, options) => {
    assert.equal(options.signal.aborted, true);
    throw new DOMException('Aborted', 'AbortError');
  };
  await assert.rejects(api('routes/optimize', {}), /route calculation took too long/i);
});

test('a successful but unreadable response does not masquerade as a completed route', async () => {
  globalThis.fetch = async () => new Response('<html>unexpected</html>', {status: 200});
  await assert.rejects(api('routes/optimize', {}), /unreadable response/);
});


test('concurrent route capacity messages are preserved without a generic outage', async () => {
  globalThis.fetch = async () => Response.json({detail: 'Another passage is being calculated. Wait for it to finish, then try again.'}, {status: 429});
  await assert.rejects(api('routes/optimize', {}), /Another passage is being calculated/);
  globalThis.fetch = async () => new Response('Busy', {status: 429});
  await assert.rejects(api('routes/optimize', {}), /Wait for it to finish/);
});
