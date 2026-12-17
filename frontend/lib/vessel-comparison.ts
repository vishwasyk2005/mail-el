import type {MapCoordinate, VesselLine} from './map-types';

type ComparedRoute = {
  optimized: {coordinates: MapCoordinate[]};
  fuel_model: {vessel_profile: {id: string; name: string}};
};

export const vesselColors: Record<string,string> = {
  chattanooga: '#57e1b4', damia: '#bf97ff', 'jinling-confidence': '#64c5ff',
};

// Keep the true centreline. Nested strokes let identical paths share a track.
export function vesselLines(routes: ComparedRoute[], selected: ComparedRoute, solo: boolean): VesselLine[] {
  const visible = solo ? [selected] : routes;
  return visible.map((route, index) => {
    const {id, name} = route.fuel_model.vessel_profile;
    return {id, name, color:vesselColors[id], coordinates:route.optimized.coordinates,
      width:solo ? 4 : 3 + 4*(visible.length-index-1)};
  });
}
