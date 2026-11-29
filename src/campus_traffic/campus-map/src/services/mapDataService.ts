import type {
  LocationFeatureCollection,
  RoadEdgeFeatureCollection,
  RoadNodeFeatureCollection,
  XiaobaiRouteFeatureCollection,
  XiaobaiStopFeatureCollection,
} from '../types/map'

export { loadSnapshotJson as loadJson } from './snapshotService'
import { loadSnapshotJson as loadJson } from './snapshotService'

async function loadGeoJson<T>(fileName: string): Promise<T> {
  const data = await loadJson<unknown>(fileName)
  if (
    typeof data !== 'object' ||
    data === null ||
    !('type' in data) ||
    data.type !== 'FeatureCollection' ||
    !('features' in data) ||
    !Array.isArray(data.features)
  ) {
    throw new Error(`${fileName} 不是合法的 GeoJSON FeatureCollection`)
  }

  return data as T
}

export function getLocations(): Promise<LocationFeatureCollection> {
  return loadGeoJson<LocationFeatureCollection>('locations.geojson')
}

export function getRoadNodes(): Promise<RoadNodeFeatureCollection> {
  return loadGeoJson<RoadNodeFeatureCollection>('road-nodes.geojson')
}

export function getRoadEdges(): Promise<RoadEdgeFeatureCollection> {
  return loadGeoJson<RoadEdgeFeatureCollection>('road-edges.geojson')
}

export function getXiaobaiStops(): Promise<XiaobaiStopFeatureCollection> {
  return loadGeoJson<XiaobaiStopFeatureCollection>('xiaobai-stops.geojson')
}

export function getXiaobaiRoutes(): Promise<XiaobaiRouteFeatureCollection> {
  return loadGeoJson<XiaobaiRouteFeatureCollection>('xiaobai-routes.geojson')
}
