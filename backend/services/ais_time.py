from datetime import datetime, timezone
import re

def parse_time(value):
    if not value:
        return None
    try:
        # AISStream emits Go timestamps such as "...548771885 +0000 UTC".
        # Keep the source string untouched elsewhere; normalize only for arithmetic.
        timestamp=str(value).strip().removesuffix(' UTC').strip().replace('Z','+00:00')
        timestamp=re.sub(r'\s+([+-]\d{2}:?\d{2})$',r'\1',timestamp)
        parsed=datetime.fromisoformat(timestamp)
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
    except (ValueError,TypeError):
        return None
