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
    profile = (mission.get('fuel_model') or {}).get('vessel_profile')

    def display_text(value):
        text = route_label_text(value) if mission.get('type') == 'route' else str(value)
        # Older saved routes mention the reference ship in their evidence notes.
        if profile and profile.get('name'):
            text = text.replace(profile['name'], profile['ship_type'].title())
        return text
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
    if profile:
        # Keep the original sources as links in the report, outside the printed JSON.
        parameters = {k:v for k,v in profile.items()
                      if k not in ('id','name','source_label','source_url','dimensions_url')}
        compact['fuel_model'] = {**mission['fuel_model'], 'vessel_profile': parameters}
        for field in ('explanation', 'recommendation'):
            if isinstance(compact.get(field), str):
                compact[field] = display_text(compact[field])
        if 'assumptions' in compact:
            compact['assumptions'] = [display_text(a) for a in compact['assumptions']]
        if 'notes' in (compact.get('evidence') or {}):
            compact['evidence'] = {**compact['evidence'], 'notes': [
                display_text(note) for note in compact['evidence']['notes']]}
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
        if profile:
            metrics.extend([('Variable fuel (t)', 'variable_fuel_t'), ('Fixed-rate fuel (t)', 'fixed_fuel_t')])
            if profile.get('hydrodynamics'):
                metrics.extend([('Extra fuel for waves (t)', 'wave_fuel_t'),
                                ('Peak engine demand (kW)', 'peak_engine_kw'),
                                ('Peak share of rated power (%)', 'peak_engine_pct')])
        comparison=''.join(f'<tr><td>{label}</td><td>{cell(mission["baseline"].get(key))}</td><td>{cell(mission["optimized"].get(key))}</td></tr>' for label,key in metrics)
        evidence=mission.get('evidence',{})
        notes=''.join(f'<li>{html.escape(display_text(note))}</li>' for note in evidence.get('notes',[]))
        title=html.escape(f'{mission.get("origin",{}).get("name","Departure")} â†’ {mission.get("destination",{}).get("name","Arrival")}')
        basis='Same cruise speed and departure; both passages evaluated along voyage-time forecasts.' if mission.get('optimization',{}).get('same_speed') else 'Saved model estimate; recalculate for voyage-time forecasts and coverage checks.'
        source = mission['baseline'].get('route_source') or {}
        if profile:
            basis += '<br><strong>' + cell(profile['ship_type'].title()) + '</strong>'
            basis += ' · ' + cell(profile['reference_tpd']) + ' t/day at 12 kn. '
            basis += f'<a href="{cell(profile["source_url"])}">Vessel data sheet</a>'
            basis += f' · <a href="{cell(profile["area_source"])}">Wind area estimate</a>'
            basis += f' · <a href="{cell(profile["carbon_source"])}">CO₂ factors</a>.'
            hydro = profile.get('hydrodynamics')
            if hydro:
                basis += (f'<br><b>Wave resistance</b> · <a href="{cell(hydro["method_url"])}">{cell(hydro["model"])}</a>'
                          f'<br><a href="{cell(profile["dimensions_url"])}">Ship dimensions</a> · '
                          f'{cell(profile["overall_m"])} m overall length, {cell(profile["beam_m"])} m beam, '
                          f'{cell(profile["draft_m"])} m reference draft and {cell(profile["engine_mcr_kw"])} kW rated power.'
                          f'<br>{cell(profile["geometry_note"])} {cell(hydro["spectrum"])}.'
                          '<br>Wave fuel is included in variable fuel. Peak engine demand uses the available forecasts.')
                if profile.get('additional_source'):
                    basis += f' <a href="{cell(profile["additional_source"])}">Length reference</a>.'
        basis += ' Baseline source: ' + html.escape(source.get('label', 'Earlier modelled sea route')) + '.'
        selection = source.get('selection') or {}
        if selection.get('method') == 'highest_estimated_fuel':
            basis += ' Savings are relative to the eligible AIS path with the highest modelled fuel use.'
        forecast_models = (mission.get('forecast_data') or {}).get('model_summary') or {}
        for kind, group in forecast_models.items():
            names = ', '.join(group.get('model_sample_hours', {}))
            basis += '<br>' + html.escape(f'{kind.title()} forecasts via Open-Meteo · {names}.')
            if group.get('mean_range') is not None:
                field = 'wave height' if kind == 'marine' else 'wind speed'
                basis += ' ' + html.escape(f"Mean {field} range across overlapping model samples was {group['mean_range']} {group['unit']}.")
        for leg in source.get('legs', []):
            basis += '<br>' + html.escape(f"{leg['origin']} → {leg['destination']} · {leg['mmsi']} · {leg['departure']} · {', '.join(leg['sources'])}")
        evidence_label='Incomplete or unverified saved forecast comparison; recalculate this passage.' if incomplete_route else evidence.get('label','Forecast-complete model estimate')
        route_summary=f'<h2>{title}</h2><p>{basis}</p><table><thead><tr><th>Passage metric</th><th>Baseline route</th><th>Optimal route</th></tr></thead><tbody>{comparison}</tbody></table><h2>Forecast evidence</h2><p>{html.escape(str(evidence_label))}</p><ul>{notes}</ul>'
        goal = mission.get('fuel_goal')
        window = mission.get('departure_window') or {}
        if goal and not incomplete_route:
            route_summary += (f'<p>{cell(goal["coast"])} coast planning target '
                              f'{cell(goal["low_pct"])}–{cell(goal["high_pct"])}%. '
                              f'The same-departure estimate is {cell(mission["savings"]["fuel_pct"])}%.</p>')
        best = window.get('best')
        if best and not incomplete_route:
            cost = ('Fuel used while waiting is excluded.' if window.get('waiting_fuel_tpd') is None else
                    f'Waiting fuel is included at {cell(window["waiting_fuel_tpd"])} t/day.')
            route_summary += (
                f'<h2>Optional departure comparison at {cell(window["speed_knots"])} knots</h2>'
                f'<p>Checked up to {html.escape(str(window["checked_paths"]))} paths every six hours over '
                f'{cell(window["window_hours"])} h. {len(window["skipped_hours"])} slots were unavailable. '
                f'The lowest estimated fuel use was at {cell(best["departure"])} with arrival at {cell(best["arrival"])}. '
                f'This saves {cell(best["combined_pct"])}% relative to the original baseline. {cost}</p>'
                f'<p>At that departure, routing saves {cell(best["route_saved_t"])} t '
                f'({cell(best["route_pct"])}% of that departure’s baseline). '
                f'The timing change contributes {cell(best["timing_saved_t"])} t. '
                'Only the original departure is used in mission totals.</p>')
    decision='This saved route cannot support a fuel-saving claim until both passages have complete forecast coverage. Recalculate it before using its estimated savings.' if incomplete_route else display_text(mission.get('explanation',mission.get('recommendation',str(mission.get('summary','')))))
    if invalid_geometry:
        route_summary = ''
        findings = ''
        assumptions = ''
        decision = 'Recalculate this passage using the current routing checks before using its estimated savings.'
    payload_heading='Original saved calculation (unverified comparison)' if incomplete_route or invalid_geometry else 'Evidence and reproducible output'
    return f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}</title><style>
    *{{box-sizing:border-box}}html{{background:#07131f;color:#eaf4fd;font:15px/1.65 "Segoe UI",system-ui,sans-serif}}
    body{{max-width:960px;margin:0 auto;padding:40px clamp(17px,4vw,48px);overflow-wrap:anywhere}}
    h1,h2{{line-height:1.22;font-weight:620;letter-spacing:-.025em}}h1{{font-size:clamp(26px,4vw,40px);margin:22px 0 9px}}
    h2{{font-size:22px;margin:34px 0 12px}}.eyebrow{{letter-spacing:2px;color:#58e6c5;border-bottom:1px solid #294558;padding-bottom:16px;font-size:13px;font-weight:650}}
    h1+p,.muted{{color:#abc2d4;font-size:13px}}.muted{{border-top:1px solid #294558;padding-top:15px}}
    button{{padding:12px 20px;background:#58e6c5;color:#062329;border:0;border-radius:9px;font-weight:650;cursor:pointer;margin:5px 0 22px}}
    svg{{display:block;width:100%;border-radius:14px;margin:12px 0 24px}}
    .forecast-notice{{margin:22px 0;padding:15px 20px;background:#342d25;color:#ffd9a3;border-left:4px solid #ffc17a;border-radius:8px}}
    table,pre{{border:1px solid #294558;border-radius:12px;background:#101f2e;overflow:hidden}}
    table{{border-spacing:0;width:100%;font-size:14px}}td,th{{text-align:left;padding:13px;vertical-align:top;border-bottom:1px solid #294558}}th{{color:#98eedc;background:#162f40}}
    pre{{font:12px/1.6 monospace;color:#b6d4db;white-space:pre-wrap;padding:16px}}
    @media(max-width:560px){{td,th{{padding:8px;font-size:12px}}table{{table-layout:fixed}}th:nth-child(2){{width:51%}}}}
    @media print{{button{{display:none}}html,body,th,pre,table,.forecast-notice{{background:white;color:#112c39}}body{{padding:0}}.eyebrow,h1+p,.muted{{color:#156759}}pre{{font-size:9px;overflow:visible}}h2{{break-after:avoid}}tr,svg{{break-inside:avoid}}}}
    </style></head><body>
    <div class="eyebrow">ROUTE OPTIMIZER</div><h1>{name}</h1><p>{html.escape(mission['id'])} · {html.escape(mission.get('created_at',''))}</p><button onclick="window.print()">Print / Save PDF</button>
    {forecast_notice}{visual}{route_summary}<h2>Decision</h2><p>{html.escape(decision)}</p>
    <h2>Agent findings</h2><table><thead><tr><th>Agent</th><th>Finding</th><th>Execution</th></tr></thead><tbody>{findings}</tbody></table>
    <h2>Assumptions and limitations</h2><ul>{assumptions}</ul><h2>{payload_heading}</h2><pre>{payload}</pre>
    <p class="muted">Decision-support prototype. Route estimates require human review.</p></body></html>'''
