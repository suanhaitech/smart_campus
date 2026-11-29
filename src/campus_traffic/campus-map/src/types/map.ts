import type { FeatureCollection, LineString, Point } from 'geojson'

export type LocationCategory = 'teaching' | 'dormitory' | 'dining' | 'other'

export interface LocationProperties {
  location_id: string
  location_name: string
  location_category: LocationCategory
}

export interface RoadNodeProperties {
  node_id: string
  node_type: 'junction' | 'endpoint' | string
}

export interface RoadEdgeProperties {
  edge_id: string
  node_a_id: string
  node_b_id: string
}

export interface XiaobaiStopProperties {
  stop_id: string
  stop_name: string
  served_locations: LocationProperties[]
  demand_enabled?: boolean
}

export interface XiaobaiRouteSegmentProperties {
  line_id: 1 | 2 | 3
  segment_index: number
  from_station_id: string
  from_station_name: string
  to_station_id: string
  to_station_name: string
  edge_sequence: string[]
  segment_length_m: number
}

export type LocationFeatureCollection = FeatureCollection<Point, LocationProperties>
export type RoadNodeFeatureCollection = FeatureCollection<Point, RoadNodeProperties>
export type RoadEdgeFeatureCollection = FeatureCollection<LineString, RoadEdgeProperties>
export type XiaobaiStopFeatureCollection = FeatureCollection<Point, XiaobaiStopProperties>
export type XiaobaiRouteFeatureCollection = FeatureCollection<
  LineString,
  XiaobaiRouteSegmentProperties
>
