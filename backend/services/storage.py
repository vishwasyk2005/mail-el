"""Durable local fallback, including original AIS observations and mission outputs."""
import json
import sqlite3
from datetime import datetime, timezone
from contextlib import contextmanager
from backend.config import SQLITE_PATH
from backend.services.route_evidence import route_comparison_complete
from backend.services.palk_passage import saved_crossing

def now():
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def connection():
    db = sqlite3.connect(SQLITE_PATH, timeout=20)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    finally:
        db.close()

def initialize():
    SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS ais (id INTEGER PRIMARY KEY, mmsi TEXT NOT NULL,
            timestamp TEXT NOT NULL, latitude REAL, longitude REAL, payload TEXT NOT NULL,
            UNIQUE(mmsi,timestamp,latitude,longitude));
        CREATE INDEX IF NOT EXISTS ais_mmsi_time ON ais(mmsi,timestamp);
        CREATE TABLE IF NOT EXISTS missions (id TEXT PRIMARY KEY, type TEXT, timestamp TEXT, payload TEXT);
        CREATE TABLE IF NOT EXISTS provider_state (id TEXT PRIMARY KEY, payload TEXT);
        ''')

def record_ais(observation):
    with connection() as db:
        db.execute('INSERT OR IGNORE INTO ais(mmsi,timestamp,latitude,longitude,payload) VALUES(?,?,?,?,?)',
            (str(observation['mmsi']),observation['timestamp'],observation['latitude'],observation['longitude'],json.dumps(observation)))

def ais_observations(limit=1000, mmsi=None):
    with connection() as db:
        if mmsi:
            rows=db.execute('SELECT payload FROM ais WHERE mmsi=? ORDER BY timestamp DESC LIMIT ?', (str(mmsi),limit)).fetchall()
        else:
            rows=db.execute('SELECT payload FROM ais ORDER BY timestamp DESC LIMIT ?', (limit,)).fetchall()
    return [json.loads(r['payload']) for r in reversed(rows)]

def live_vessels():
    with connection() as db:
        rows=db.execute('SELECT a.payload FROM ais a JOIN (SELECT mmsi,MAX(id) id FROM ais GROUP BY mmsi) b ON a.id=b.id ORDER BY a.id DESC LIMIT 2000').fetchall()
    return [json.loads(r['payload']) for r in rows]

def ais_count():
    with connection() as db:
        return db.execute('SELECT COUNT(*) FROM ais').fetchone()[0]

def save_mission(mission):
    with connection() as db:
        db.execute('INSERT OR REPLACE INTO missions VALUES(?,?,?,?)',(mission['id'],mission['type'],now(),json.dumps(mission,allow_nan=False)))

def mission_by_id(identifier):
    with connection() as db:
        row=db.execute("SELECT payload FROM missions WHERE id=? AND type='route'",(identifier,)).fetchone()
    return json.loads(row['payload']) if row else None

def recent_missions(limit=50):
    with connection() as db:
        rows=db.execute("SELECT payload FROM missions WHERE type='route' ORDER BY timestamp DESC,rowid DESC LIMIT ?", (limit,)).fetchall()
    return [json.loads(r['payload']) for r in rows]

def mission_summaries(limit=30,offset=0,mission_type=None):
    where="WHERE type='route'"
    if mission_type:
        where += ' AND type=?'
    parameters=(mission_type,) if mission_type else ()
    with connection() as db:
        total=db.execute(f'SELECT COUNT(*) FROM missions {where}',parameters).fetchone()[0]
        rows=db.execute(f'''SELECT id,type,timestamp,
            json_extract(payload,'$.origin.name') origin,
            json_extract(payload,'$.destination.name') destination
            FROM missions {where} ORDER BY timestamp DESC,rowid DESC LIMIT ? OFFSET ?''',(*parameters,limit,offset)).fetchall()
    result=[]
    for row in rows:
        title=f"{row['origin']} → {row['destination']}"
        result.append({'id':row['id'],'type':row['type'],'created_at':row['timestamp'],'title':title or 'Maritime mission','report_url':f"/api/reports/{row['id']}"})
    return {'missions':result,'total':total}

def impact_summary():
    """Latest scenario estimate per port pair; repeating a demo is not real-world impact."""
    with connection() as db:
        # Sort only small scalar values. Pulling all historical segment arrays
        # into this sort can force a very large SQLite temporary-file spill.
        rows=db.execute('''SELECT id,type,
            json_extract(payload,'$.origin.id') origin,
            json_extract(payload,'$.destination.id') destination,
            json_extract(payload,'$.savings.fuel_t') fuel,
            json_extract(payload,'$.savings.co2_t') co2,
            json_extract(payload,'$.fuel_model.vessel_profile.variable_fuel') main_grade,
            json_extract(payload,'$.fuel_model.vessel_profile.fixed_fuel') aux_grade,
            json_extract(payload,'$.baseline.fixed_fuel_t') - json_extract(payload,'$.optimized.fixed_fuel_t') aux_saved,
            json_type(payload,'$.evidence.complete_comparison') coverage_flag_type,
            json_extract(payload,'$.port_access.version') access_version,
            json_type(payload,'$.passage_restrictions.palk_through_passage_excluded') palk_checked
            FROM missions WHERE type='route' ORDER BY timestamp DESC,rowid DESC''').fetchall()
        routes={};excluded_routes=0
        distillates={'MDO':0.,'MGO':0.}
        mix_known=True
        for row in rows:
            if row['type']=='route':
                key=(row['origin'],row['destination'])
                if key in routes:continue
                # Reserve the newest run before checking support. A newer incomplete
                # calculation must never revive savings from an older complete run.
                routes[key]=(0,0)
                if row['access_version'] != 1:
                    excluded_routes += 1
                    continue
                if row['palk_checked'] != 'true':
                    paths = db.execute("""SELECT json_extract(payload,'$.baseline.coordinates'),
                        json_extract(payload,'$.optimized.coordinates') FROM missions WHERE id=?""",
                        (row['id'],)).fetchone()
                    if saved_crossing({k: {'coordinates': json.loads(coords or '[]')}
                                       for k, coords in zip(('baseline', 'optimized'), paths)}):
                        excluded_routes += 1
                        continue
                if row['coverage_flag_type'] is not None:
                    support={'evidence':{'complete_comparison':row['coverage_flag_type']=='true'}}
                else:
                    # Legacy proof is needed only for the newest run of this
                    # directed pair. Primary-key lookup does not sort arrays.
                    details=db.execute('''SELECT
                        json_extract(payload,'$.baseline.voyage_conditions') baseline_conditions,
                        json_extract(payload,'$.optimized.voyage_conditions') optimized_conditions
                        FROM missions WHERE id=?''',(row['id'],)).fetchone()
                    support={name:{'voyage_conditions':json.loads(details[name+'_conditions'] or 'null')}
                             for name in ('baseline','optimized')}
                if route_comparison_complete(support):
                    routes[key]=(row['fuel'] or 0,row['co2'] or 0)
                    # Custom burns use the model's default residual-fuel benchmark.
                    main=row['main_grade'] or 'HFO'
                    aux=row['aux_grade'] or main
                    fixed=row['aux_saved'] if main!=aux else 0.
                    if fixed is None or any(g not in ('HFO','MDO','MGO') for g in (main,aux)):
                        mix_known=False
                        continue
                    if main in distillates:
                        distillates[main]+=(row['fuel'] or 0)-fixed
                    # A longer passage can burn more auxiliary fuel.
                    if aux in distillates:
                        distillates[aux]+=fixed
                else:
                    excluded_routes+=1
    return {'fuel_saved_t':round(sum(v[0] for v in routes.values()),3),'co2_avoided_t':round(sum(v[1] for v in routes.values()),3),
        'mdo_saved_t':round(distillates['MDO'],4) if mix_known else None,
        'mgo_saved_t':round(distillates['MGO'],4) if mix_known else None,
        'unique_route_scenarios':len(routes),'reports_generated':len(rows),
        'unsupported_route_scenarios':excluded_routes,
        'impact_methodology':'Potential model savings from forecast-complete latest runs of each distinct origin/destination pair, not completed voyages. A newer incomplete run contributes zero; older savings are not revived.'}

def save_provider(identifier, state):
    with connection() as db:
        db.execute('INSERT OR REPLACE INTO provider_state VALUES(?,?)',(identifier,json.dumps(state)))
