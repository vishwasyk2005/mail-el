import html
import json
import re
from backend.services.route_evidence import route_comparison_complete
from backend.services.palk_passage import saved_crossing


def route_label_text(value):
    """Present current route names while retaining stored evidence verbatim."""
    text=str(value)
    for old,new in ((r'\bshortest(?:[- ]distance)? sea route\b','baseline route'),
                    (r'\bshortest[- ]distance route\b','baseline route'),
                    (r'\bocean[- ]aware route\b','optimal route'),
                    (r'\bocean[- ]aware candidate\b','optimal route'),
                    (r'\benvironment[- ]aware route\b','optimal route'),
                    (r'\bocean[- ]aware alternatives\b','alternative routes')):
        text=re.sub(old,new,text,flags=re.IGNORECASE)
    return text

def render_report(mission):
    name='Green Route Report'
    trace=mission.get('trace',[])
    display_text=route_label_text if mission.get('type')=='route' else str
    incomplete_route=mission.get('type')=='route' and not route_comparison_complete(mission)
    old_endpoints = mission.get('type') == 'route' and (mission.get('port_access') or {}).get('version') != 1
    shallow_crossing = mission.get('type') == 'route' and saved_crossing(mission)
    invalid_geometry = old_endpoints or shallow_crossing
    forecast_notice=''
    if shallow_crossing:
        forecast_notice='<aside class="forecast-notice" role="note"><strong>Saved route needs recalculation</strong><p>This route crossed the shallow passage between India and Sri Lanka. Its distance and fuel comparison are unsuitable for an ocean-going cargo ship. Its savings are excluded from impact totals.</p></aside>'
    elif old_endpoints:
        forecast_notice='<aside class="forecast-notice" role="note"><strong>Saved route needs recalculation</strong><p>The original port endpoints predate the harbour-side coastline check. Recalculate the passage to see the corrected geometry and fuel comparison. Old savings are excluded from impact totals.</p></aside>'
    elif incomplete_route:
        forecast_notice='<aside class="forecast-notice" role="note"><strong>Saved route needs recalculation</strong><p>This saved comparison does not establish complete current, wave and wind forecast coverage on both passages. Its reported fuel and CO2 savings are not forecast-supported and are excluded from impact totals. Recalculate the passage to fetch missing forecasts and apply the current comparison checks. Original saved values are retained below for inspection.</p></aside>'
    findings=''.join(f"<tr><td>{html.escape(t['agent_name'])}</td><td><b class=\"status-{html.escape(str(t.get('status','COMPLETED')).lower())}\">{html.escape(str(t.get('status','COMPLETED')))}</b> {html.escape(display_text(t['message']))}</td><td>{t.get('execution_ms',0):.1f} ms</td></tr>" for t in trace)
    assumptions=''.join(f'<li>{html.escape(display_text(a))}</li>' for a in mission.get('assumptions',[]))
    coords=mission.get('optimized',{}).get('coordinates',[])
    visual=''
    if coords and not invalid_geometry:
        xs=[p[0] for p in coords];ys=[p[1] for p in coords]
        xmin,xmax,ymin,ymax=min(xs),max(xs),min(ys),max(ys)
        points=' '.join(f'{30+(p[0]-xmin)/max(xmax-xmin,.01)*680:.1f},{270-(p[1]-ymin)/max(ymax-ymin,.01)*240:.1f}' for p in coords)
        visual=f'<svg viewBox="0 0 740 300" role="img" aria-label="Computed mission geometry"><rect width="740" height="300" fill="#102a3a"/><polyline points="{points}" fill="none" stroke="#36cfc1" stroke-width="3"/></svg><p class="muted">Computed mission geometry, schematic coordinate projection; not a navigational chart.</p>'
    compact={k:v for k,v in mission.items() if k not in ('trace','vessel')}
    payload=html.escape(json.dumps(compact,indent=2,ensure_ascii=False))
    route_summary=''
    if mission.get('type')=='route' and mission.get('baseline') and mission.get('optimized'):
        def cell(value):
            return html.escape(f'{value:,.3f}' if isinstance(value,(int,float)) else str(value) if value is not None else 'Unavailable')
        metrics=[('Distance (nm)','distance_nm'),('Voyage time (hours)','duration_hours'),
                 ('Estimated fuel (tonnes)','fuel_t'),('Estimated CO2 (tonnes)','co2_t'),
                 ('Cruise speed (knots)','speed_knots'),('Current coverage (%)','current_coverage_pct'),
                 ('Average wave height (m)','mean_wave_height'),('Average wave period (seconds)','mean_wave_period'),
                 ('Average ocean-current speed (m/s)','mean_current_speed_ms'),
                 ('Helpful current push along the route (knots)','mean_current_knots'),
                 ('Average wind speed (m/s)','mean_wind_speed_ms'),
                 ('Wave coverage (%)','wave_coverage_pct'),('Wind coverage (%)','wind_coverage_pct')]
        comparison=''.join(f'<tr><td>{label}</td><td>{cell(mission["baseline"].get(key))}</td><td>{cell(mission["optimized"].get(key))}</td></tr>' for label,key in metrics)
        evidence=mission.get('evidence',{})
        notes=''.join(f'<li>{html.escape(display_text(note))}</li>' for note in evidence.get('notes',[]))
        title=html.escape(f'{mission.get("origin",{}).get("name","Departure")} â†’ {mission.get("destination",{}).get("name","Arrival")}')
        basis='Same cruise speed and departure; both passages evaluated along voyage-time forecasts.' if mission.get('optimization',{}).get('same_speed') else 'Saved model estimate; recalculate for voyage-time forecasts and coverage checks.'
        source = mission['baseline'].get('route_source') or {}
        basis += ' Baseline source: ' + html.escape(source.get('label', 'Earlier modelled sea route')) + '.'
        for leg in source.get('legs', []):
            basis += '<br>' + html.escape(f"{leg['origin']} → {leg['destination']} · {leg['mmsi']} · {leg['departure']} · {', '.join(leg['sources'])}")
        evidence_label='Incomplete or unverified saved forecast comparison; recalculate this passage.' if incomplete_route else evidence.get('label','Forecast-complete model estimate')
        route_summary=f'<h2>{title}</h2><p>{basis}</p><table><thead><tr><th>Passage metric</th><th>Baseline route</th><th>Optimal route</th></tr></thead><tbody>{comparison}</tbody></table><h2>Forecast evidence</h2><p>{html.escape(str(evidence_label))}</p><ul>{notes}</ul>'
    decision='This saved route cannot support a fuel-saving claim until both passages have complete forecast coverage. Recalculate it before using its estimated savings.' if incomplete_route else display_text(mission.get('explanation',mission.get('recommendation',str(mission.get('summary','')))))
    if invalid_geometry:
        route_summary = ''
        findings = ''
        assumptions = ''
        decision = 'Recalculate this passage using the current routing checks before using its estimated savings.'
    payload_heading='Original saved calculation (unverified comparison)' if incomplete_route or invalid_geometry else 'Evidence and reproducible output'
    return f'''<!doctype html><html><head><meta charset="utf-8"><title>{name}</title><style>
    body{{font:15px/1.6 system-ui;color:#152b3c;max-width:960px;margin:48px auto;padding:0 30px}}h1{{font-size:32px}}h2{{margin-top:32px}}.eyebrow{{letter-spacing:3px;color:#087d75}}.muted{{color:#526979;font-size:12px}}.forecast-notice{{margin:24px 0;padding:16px 20px;background:#fff4df;border-left:4px solid #b77912}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;border-bottom:1px solid #dce5e9;padding:10px}}pre{{font-size:11px;white-space:pre-wrap;background:#f0f5f7;padding:20px;overflow-wrap:anywhere}}button{{padding:10px 18px;background:#087d75;color:white;border:0;border-radius:8px}}@media print{{button{{display:none}}body{{margin:0}}pre{{font-size:9px}}}}</style></head><body>
    <div class="eyebrow">SAMUDRARAKSHAK AI</div><h1>{name}</h1><p>{html.escape(mission['id'])} Â· {html.escape(mission.get('created_at',''))}</p><button onclick="window.print()">Print / Save PDF</button>
    {forecast_notice}{visual}{route_summary}<h2>Decision</h2><p>{html.escape(decision)}</p>
    <h2>Agent findings</h2><table><thead><tr><th>Agent</th><th>Finding</th><th>Execution</th></tr></thead><tbody>{findings}</tbody></table>
    <h2>Assumptions and limitations</h2><ul>{assumptions}</ul><h2>{payload_heading}</h2><pre>{payload}</pre>
    <p class="muted">Decision-support prototype. Route estimates require human review.</p></body></html>'''
