export type MapCoordinate = [longitude: number, latitude: number];

export interface MapPosition { latitude: number; longitude: number }

export interface MapVessel extends MapPosition {
  id: string;
  name: string;
  heading?: number | null;
  speed?: number | null;
  provenance?: string;
  timestamp?: string;
  type?: string;
  risk?: number;
  track?: MapCoordinate[];
}

export interface MapPort extends MapPosition {
  id: string;
  name: string;
  country?: string;
  provenance?: string;
}

export interface MapRoute {
  vesselLines?: VesselLine[];
  spaceVessels?: boolean;
  port_access?: {origin: MapApproach; destination: MapApproach};
  baseline?: { coordinates: MapCoordinate[]; route_source?: { label: string; type: string; estimated_joins: MapCoordinate[][] } };
  optimized?: { coordinates: MapCoordinate[] };
}

export interface VesselLine {
  id: string;
  name: string;
  coordinates: MapCoordinate[];
  color: string;
  width: number;
}

interface MapApproach { coordinates: MapCoordinate; label: string }

/** Velocities must be metres/second; directions point TOWARD clockwise from north. */
export interface MapMarineSample extends MapPosition {
  timestamp?: string;
  current_velocity?: number | null;
  current_direction?: number | null;
  wave_height?: number | null;
  provenance?: string;
}

export interface MapFocus extends MapPosition { zoom?: number; id?: string | number }
export interface MapLayers {
  vessels: boolean;
  ports: boolean;
  currents: boolean;
  boundaries: boolean;
  routes: boolean;
  grid: boolean;
}

export interface MapGeometry {
  type: string;
  coordinates?: unknown;
  geometries?: MapGeometry[];
}

export interface MapGeography {
  type: string;
  features?: { geometry: MapGeometry | null; properties?: Record<string, unknown> }[];
  geometry?: MapGeometry;
  coordinates?: unknown;
}

export interface OceanMapProps {
  lightMode?: boolean;
  googleMapsKey?: string;
  vessels?: MapVessel[];
  ports?: MapPort[];
  previewPorts?: { departure: string; arrival: string };
  route?: MapRoute | null;
  marine?: MapMarineSample[];
  selectedVesselId?: string | null;
  onVesselSelect?: (vessel: MapVessel) => void;
  onPortSelect?: (port: MapPort) => void;
  onCameraChange?: (camera: MapFocus) => void;
  focus?: MapFocus | null;
  layers?: Partial<MapLayers>;
  onVesselVisibilityChange?: (visible: boolean) => void;
  onLayerChange?: (layer: keyof MapLayers, visible: boolean) => void;
  geography?: MapGeography | null;
  worldGeography?: MapGeography | null;
  boundaries?: MapGeography | null;
  protectedAreas?: MapGeography | null;
  /** Normally measured from surrounding panels; override for a different host layout. */
  controlInsets?: { left?: number; right?: number };
  className?: string;
  /** Suppress built-in bottom-left legend if the surrounding application supplies one. */
  hideLegend?: boolean;
  cinematicIntro?: boolean;
}

export interface OceanMapHandle {
  flyToIndia: () => void;
  flyToKarnatakaCoast: () => void;
  flyToRoute: (origin?: MapPosition, destination?: MapPosition) => void;
  followVessel: (id: string) => void;
  showWholeMissionArea: () => void;
}
