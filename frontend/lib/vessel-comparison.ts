import type {MapCoordinate, VesselLine} from './map-types';

type ProfileLabel = {ship_type: string};
export type ComparisonView = 'spaced' | 'exact' | 'single';

export function vesselLabel(profile: ProfileLabel): string {
  return profile.ship_type.replace(/\b[a-z]/g, letter => letter.toUpperCase());
}

// Agent details include the model inputs. Keep the numeric evidence while
// leaving reference vessel identifiers and document URLs out of the preview.
export function evidencePreview(key: string, value: any) {
  if (key !== 'vessel_profile' || !value?.ship_type) return value;
  const {id, name, source_label, source_url, dimensions_url, ...parameters} = value;
  return parameters;
}

type ComparedRoute = {
  optimized: {coordinates: MapCoordinate[]};
  fuel_model: {vessel_profile: ProfileLabel & {id: string}};
};

// The 3D map requires literal colours, while the 2D chart and legend can
// share the theme's CSS variables.
export const satelliteColors: Record<string,string> = {
  chattanooga: '#57e1b4', damia: '#c3a0ff', 'jinling-confidence': '#ff917b',
};
export const vesselColors: Record<string,string> = {
  chattanooga: `var(--container-route, ${satelliteColors.chattanooga})`,
  damia: `var(--tanker-route, ${satelliteColors.damia})`,
  'jinling-confidence': `var(--bulk-route, ${satelliteColors['jinling-confidence']})`,
};

// Always pass the original coordinates. Exact mode uses nested stroke widths.
export function vesselLines(routes: ComparedRoute[], selected: ComparedRoute, solo: boolean): VesselLine[] {
  const visible = solo ? [selected] : routes;
  return visible.map((route, index) => {
    const profile = route.fuel_model.vessel_profile;
    return {id:profile.id, name:vesselLabel(profile), color:vesselColors[profile.id], coordinates:route.optimized.coordinates,
      width:solo ? 4 : 3 + 4*(visible.length-index-1)};
  });
}
