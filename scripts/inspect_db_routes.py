import sqlite3, json
conn = sqlite3.connect('data/cached/samudra.sqlite3')
rows = conn.execute("SELECT id, type, payload FROM missions WHERE type='route' ORDER BY timestamp ASC LIMIT 5").fetchall()
print(f"Total route missions in DB: {len(rows)}")
for r in rows:
    data = json.loads(r[2])
    print('ID:', r[0])
    orig = data.get('origin', {}).get('name')
    dest = data.get('destination', {}).get('name')
    sav = data.get('savings', {})
    print(f"Route: {orig} -> {dest} | fuel saved: {sav.get('fuel_pct')}%")
    coords_opt = data.get('optimized', {}).get('coordinates', [])
    coords_base = data.get('baseline', {}).get('coordinates', [])
    print(f"Opt coords: {len(coords_opt)} | Base coords: {len(coords_base)}")
    if coords_opt:
        print("  Opt first 3:", coords_opt[:3])
        print("  Opt last 3:", coords_opt[-3:])
