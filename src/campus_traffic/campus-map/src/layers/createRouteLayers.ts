import L from 'leaflet'
import type { XiaobaiRouteFeatureCollection } from '../types/map'
import type { XiaobaiLineId } from '../types/scheduling'

export function createRouteLayers(routes: XiaobaiRouteFeatureCollection, routeColors: Record<XiaobaiLineId, string>) {
  const routeLayerGroups = new Map<XiaobaiLineId, L.LayerGroup>()
  const routeMainLayers = new Map<XiaobaiLineId, L.Polyline[]>()
  const routeCasingLayers = new Map<XiaobaiLineId, L.Polyline[]>()
      for (const lineId of [1, 2, 3] as const) {
        routeLayerGroups.set(lineId, L.layerGroup())
        routeMainLayers.set(lineId, [])
        routeCasingLayers.set(lineId, [])
      }
      for (const feature of routes.features) {
        const lineId = feature.properties.line_id
        const latLngs = feature.geometry.coordinates.map(([longitude, latitude]) =>
          L.latLng(latitude, longitude),
        )
        const casing = L.polyline(latLngs, {
          pane: 'route-casing-pane',
          interactive: false,
          opacity: 0,
          lineCap: 'round',
          lineJoin: 'round',
        })
        const route = L.polyline(latLngs, {
          pane: 'route-pane',
          color: routeColors[lineId],
          weight: 4,
          opacity: 0.82,
          lineCap: 'round',
          lineJoin: 'round',
        })
        route.bindTooltip(`${lineId}号线`, {
          sticky: true,
          className: 'map-tooltip',
        })
        route.on('mouseover', () => {
          casing.bringToFront()
          route.bringToFront()
        })
        routeCasingLayers.get(lineId)?.push(casing)
        routeMainLayers.get(lineId)?.push(route)
        routeLayerGroups.get(lineId)?.addLayer(casing).addLayer(route)
      }
  return { routeLayerGroups, routeMainLayers, routeCasingLayers }
}
