"""Dated Mumbai delivered bunker assessments for valuing modelled fuel savings."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from html import unescape
import json
import logging
import math
import re

import httpx

from backend.config import CACHED
from scripts.refresh_route_forecasts import write_atomic


MARKET = 'https://commodityscope.com/places/mumbai'
FX = 'https://www.rbi.org.in/'
SERIES = {'vlsfo': 'CS-BUNK-INBOM-VLSFO05-DLV', 'mgo05': 'CS-BUNK-INBOM-MGO05-DLV',
          'mgo01': 'CS-BUNK-INBOM-MGO01-DLV'}
# Public assessments in USD per metric tonne and the FBIL INR per USD reference
# published on the RBI homepage. Always display both dates, including offline.
REFERENCE = {'fuel_date': '2026-12-16', 'fx_date': '2026-12-17', 'inr_per_usd': 92.1442,
             'vlsfo': 824.92, 'mgo05': 1394.30, 'mgo01': 1402.10}
CACHE = CACHED / 'mumbai_bunkers.json'
IST = timezone(timedelta(hours=5, minutes=30))
logger = logging.getLogger(__name__)


def _validate(quote, previous, today):
    for key in ('fuel_date', 'fx_date'):
        if not date.fromisoformat(previous[key]) <= date.fromisoformat(quote[key]) <= today:
            raise ValueError('Old or future market observation')
    if abs((date.fromisoformat(quote['fuel_date']) - date.fromisoformat(quote['fx_date'])).days) > 4:
        raise ValueError('Fuel and currency dates too far apart')
    for key in (*SERIES, 'inr_per_usd'):
        n = quote[key]
        if type(n) not in (int, float) or not math.isfinite(n) or n <= 0:
            raise ValueError('Invalid market value')
    return {key: quote[key] for key in REFERENCE}


def current_prices():
    today = datetime.now(IST).date()
    try:
        quote = _validate(json.loads(CACHE.read_bytes()), REFERENCE, today)
    except (OSError, ValueError, KeyError, TypeError):
        quote = REFERENCE
    return {**quote, 'market_url': MARKET, 'fx_url': FX}


def _rbi_rate(html):
    text = ' '.join(unescape(re.sub(r'<[^>]*>', ' ', html)).split())
    match = re.search(r'INR / 1 USD\s*:\s*([\d.]+).{0,400}?\(As at [^()]*? of (\w+ \d{1,2}, \d{4})\)', text, re.I)
    if not match:
        raise ValueError('RBI reference rate unavailable')
    return float(match[1]), datetime.strptime(match[2], '%B %d, %Y').date().isoformat()


async def fetch_prices(client, key, previous, today):
    quote = {}
    for grade, code in SERIES.items():
        response = await client.get('https://commodityscope.com/desk/api/feed/' + code,
                                    headers={'X-Api-Key': key})
        row = response.raise_for_status().json()
        if row['code'] != code or row['unit'] != 'USD/mt':
            raise ValueError('Unexpected bunker series or unit')
        point = row['latest']
        if point['date'] != quote.setdefault('fuel_date', point['date']):
            raise ValueError('Incomplete market update')
        quote[grade] = point['value']
    response = await client.get(FX)
    quote['inr_per_usd'], quote['fx_date'] = _rbi_rate(response.raise_for_status().text)
    return _validate(quote, previous, today)


async def refresh_prices(key):
    # Never delay bootstrap, and never replace a complete price set with a partial one.
    while True:
        try:
            async with httpx.AsyncClient(timeout=12) as client:
                quote = await fetch_prices(client, key, current_prices(), datetime.now(IST).date())
            write_atomic(CACHE, quote)
        except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError, OverflowError):
            logger.warning('Mumbai bunker update unavailable. Keeping the last dated assessment.')
        await asyncio.sleep(6 * 3600)
