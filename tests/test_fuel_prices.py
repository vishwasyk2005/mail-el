from datetime import date

import httpx
import pytest

from backend.services import fuel_prices as prices


def test_dated_price_fallback_and_validation(monkeypatch, tmp_path):
    cache = tmp_path/'prices.json'
    monkeypatch.setattr(prices,'CACHE',cache)
    cache.write_text('{"vlsfo": 1}')
    assert prices.current_prices()['vlsfo'] == prices.REFERENCE['vlsfo']
    today = date(2026,12,18)
    for invalid in ({'vlsfo':-3}, {'mgo05':float('nan')}, {'inr_per_usd':0},
                    {'fx_date':'2027-01-01'}, {'fuel_date':'2026-05-01'}):
        with pytest.raises(ValueError):
            prices._validate({**prices.REFERENCE,**invalid}, prices.REFERENCE,today)


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', [None, 'code', 'unit', 'date'])
async def test_only_complete_matching_markets_are_accepted(fault):
    def send(request):
        if request.url.host=='www.rbi.org.in':
            assert 'X-Api-Key' not in request.headers
            return httpx.Response(200,text='<b>INR / 1 USD</b> : 91.1234 (As at 1.00pm of December 18, 2026)')
        assert request.headers['X-Api-Key']=='test'
        code = request.url.path.split('/')[-1]
        row = {'code':code,'unit':'USD/mt','latest':{'value':875.33,'date':'2026-12-18'}}
        if code == prices.SERIES['mgo01'] and fault:
            if fault=='date':
                row['latest']['date']='2026-12-17'
            else:
                row[fault]='unrelated'
        return httpx.Response(200,json=row)

    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        request = prices.fetch_prices(client,'test',prices.REFERENCE,date(2026,12,18))
        if fault:
            with pytest.raises(ValueError):
                await request
        else:
            quote = await request
            assert quote['vlsfo']==875.33 and quote['inr_per_usd']==91.1234
            assert quote['fuel_date']==quote['fx_date']=='2026-12-18'
