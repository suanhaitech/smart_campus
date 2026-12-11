<script setup lang="ts">
import { createRouteLayers } from '../layers/createRouteLayers'
import mapPalette from '../map-palette.json'
import { useMapSelection } from '../composables/useMapSelection'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import L from 'leaflet'
import DemandControlPanel from './DemandControlPanel.vue'
import V6ScheduleControlPanel from './V6ScheduleControlPanel.vue'
import {
  getLocations,
  getRoadEdges,
  getRoadNodes,
  getXiaobaiStops,
  getXiaobaiRoutes,
} from '../services/mapDataService'
import {
  getDemandByEvent,
  getDemandRadius,
  getEventSummary,
  loadDemandData,
  weekdayLabel,
} from '../services/demandDataService'
import {
  getSchedulingEvent,
  loadSchedulingData,
  vehicleLineWeight,
} from '../services/schedulingDataService'
import type {
  DemandSelection,
  StationDemandDataset,
  StationDemandRecord,
} from '../types/demand'
import type {
  LocationCategory,
  LocationProperties,
  RoadEdgeProperties,
  RoadNodeProperties,
  XiaobaiStopProperties,
} from '../types/map'
import type {
  V6ScheduleEvent,
  V6SchedulingDataset,
  XiaobaiLineId,
} from '../types/scheduling'

const props = defineProps<{ taskMode?: boolean }>()
let disposed = false
const mapContainer = ref<HTMLDivElement | null>(null)
const map = shallowRef<L.Map | null>(null)
const isLoading = ref(true)
const errorMessage = ref('')
const warningMessage = ref('')
const isDemandLoading = ref(true)
const demandErrorMessage = ref('')
const demandDataset = shallowRef<StationDemandDataset | null>(null)
const { week: selectedWeek, day: selectedDayOfWeek, eventTime: selectedEventTime, windowStart: selectedWindowStart, initialize: initializeSelection } = useMapSelection()
const pinnedRun = new URLSearchParams(window.location.search).has('run')
const retrySnapshot = () => window.location.reload()
const mapMode = ref<'demand' | 'scheduling'>(props.taskMode || pinnedRun ? 'scheduling' : 'demand')
const isScheduleLoading = ref(true)
const scheduleErrorMessage = ref('')
const schedulingDataset = shallowRef<V6SchedulingDataset | null>(null)
const selectedScheduleWeek = selectedWeek
const selectedScheduleDayOfWeek = selectedDayOfWeek
const selectedLine = ref<'all' | '1' | '2' | '3'>('all')
const demandMarkers = new Map<string, L.CircleMarker>()
const xiaobaiStopMarkers = new Map<string, L.CircleMarker>()
const xiaobaiStopProperties = new Map<string, XiaobaiStopProperties>()
const routeLayerGroups = new Map<XiaobaiLineId, L.LayerGroup>()
const routeMainLayers = new Map<XiaobaiLineId, L.Polyline[]>()
const routeCasingLayers = new Map<XiaobaiLineId, L.Polyline[]>()
const stopsByLine = new Map<XiaobaiLineId, Set<string>>()

const currentSelection = computed<DemandSelection>(() => ({
  week: selectedWeek.value,
  dayOfWeek: selectedDayOfWeek.value,
  eventTime: selectedEventTime.value,
}))
const currentDemandRecords = computed<StationDemandRecord[] | undefined>(() => {
  const dataset = demandDataset.value
  if (!dataset || !selectedEventTime.value) {
    return undefined
  }
  return getDemandByEvent(
    dataset,
    selectedWeek.value,
    selectedDayOfWeek.value,
    selectedEventTime.value,
  )
})
const currentDemandSummary = computed(() => {
  const records = currentDemandRecords.value
  return records ? getEventSummary(records) : null
})
const isDemandDataMissing = computed(
  () => demandDataset.value !== null && currentDemandRecords.value === undefined,
)
const currentScheduleEvent = computed<V6ScheduleEvent | null>(() => {
  const dataset = schedulingDataset.value
  if (!dataset || !selectedWindowStart.value) {
    return null
  }
  return (
    getSchedulingEvent(
      dataset,
      selectedScheduleWeek.value,
      selectedScheduleDayOfWeek.value,
      selectedWindowStart.value,
    ) ?? null
  )
})

const routeColors: Record<XiaobaiLineId, string> = {
  1: mapPalette['route-line-1'],
  2: mapPalette['route-line-2'],
  3: mapPalette['route-line-3'],
}

const teachingIconSvg = `
  <svg viewBox="0 0 32 32" aria-hidden="true">
    <path d="M6 26h20M8 26V13l8-6 8 6v13M12 15h8M12 19h3m2 0h3M12 23h3m2 0h3" />
  </svg>
`

const dormitoryIconSvg = `
  <svg viewBox="0 0 32 32" aria-hidden="true">
    <path d="M7 26V13l9-7 9 7v13M11 26V16h10v10M14 26v-6h4v6" />
  </svg>
`

const diningIconSvg = `
  <svg viewBox="0 0 32 32" aria-hidden="true">
    <path d="M9 6v9m4-9v9m-4 0h4m-2 0v11M22 6v20m0-20c-5 2-5 10 0 11" />
  </svg>
`

const otherIconSvg = `
  <svg viewBox="0 0 32 32" aria-hidden="true">
    <circle cx="16" cy="16" r="8" />
    <path d="M16 11v10M11 16h10" />
  </svg>
`

interface LabelPlacement {
  direction: L.Direction
  offset: L.Point
}

const labelPlacements: Record<string, LabelPlacement> = {
  D01: { direction: 'right', offset: L.point(8, 0) },
  D02: { direction: 'right', offset: L.point(8, -8) },
  D03: { direction: 'right', offset: L.point(8, 9) },
  D04: { direction: 'right', offset: L.point(8, 0) },
  D05: { direction: 'right', offset: L.point(8, 0) },
  D06: { direction: 'right', offset: L.point(8, 0) },
  T01: { direction: 'bottom', offset: L.point(0, 9) },
  T02: { direction: 'left', offset: L.point(-8, -20) },
  T03: { direction: 'right', offset: L.point(8, -10) },
  T04: { direction: 'bottom', offset: L.point(0, 9) },
  T05: { direction: 'right', offset: L.point(8, 0) },
  T06: { direction: 'left', offset: L.point(-8, 0) },
  T07: { direction: 'left', offset: L.point(-8, 10) },
  T08: { direction: 'right', offset: L.point(8, 17) },
  T09: { direction: 'left', offset: L.point(-8, -9) },
  T10: { direction: 'right', offset: L.point(8, -17) },
  T11: { direction: 'top', offset: L.point(0, -18) },
  T12: { direction: 'left', offset: L.point(-8, 0) },
  T13: { direction: 'left', offset: L.point(-8, 18) },
  T14: { direction: 'left', offset: L.point(-8, 0) },
  T15: { direction: 'left', offset: L.point(-8, 0) },
}

function cssColor(name: keyof typeof mapPalette): string {
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(`--${name}`)
    .trim()
  return value || mapPalette[name]
}

function escapeHtml(value: string): string {
  return value.replace(
    /[&<>"']/g,
    (character) =>
      ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;',
      })[character] ?? character,
  )
}

function createXiaobaiStopPopup(
  properties: XiaobaiStopProperties,
  demand?: StationDemandRecord,
  selection?: DemandSelection,
): HTMLElement {
  const container = document.createElement('section')
  container.className = 'xiaobai-stop-popup'

  const eyebrow = document.createElement('span')
  eyebrow.className = 'xiaobai-stop-popup__eyebrow'
  eyebrow.textContent = 'XIAOBAI STOP'
  container.append(eyebrow)

  const title = document.createElement('strong')
  title.className = 'xiaobai-stop-popup__title'
  title.textContent = properties.stop_name
  container.append(title)

  const stopId = document.createElement('p')
  stopId.className = 'xiaobai-stop-popup__meta'
  stopId.textContent = `站点编号：${properties.stop_id}`
  container.append(stopId)

  if (demand && selection) {
    const event = document.createElement('p')
    event.className = 'xiaobai-stop-popup__event'
    event.textContent = `第${selection.week}周 · ${weekdayLabel(selection.dayOfWeek)} · ${selection.eventTime}`
    container.append(event)

    const metrics = document.createElement('dl')
    metrics.className = 'xiaobai-stop-popup__metrics'
    const metricValues: Array<[string, string]> = demand.expected_boarding_count !== undefined
      ? [[demand.effective_expected !== undefined ? '有效期望乘车人数' : '期望乘车人数', `${demand.mean_demand.toFixed(1)}人`],
         ['取整预测人数', `${demand.effective_predicted ?? demand.predicted_boarding_count}人`]]
      : [['平均需求', `${demand.mean_demand.toFixed(1)}人`],
         ['中位需求', `${Math.round(demand.p50_demand ?? 0)}人`],
         ['Monte Carlo 90%仿真区间', `${Math.round(demand.p05_demand ?? 0)}～${Math.round(demand.p95_demand ?? 0)}人`]]
    if (demand.effective_expected !== undefined) {
      for (const [label, value] of [['潜在预测人数', demand.predicted_boarding_count], ['直达人数', demand.direct_predicted], ['未覆盖人数', demand.uncovered_predicted], ['同站排除人数', demand.same_stop_excluded_predicted]] as const) {
        metricValues.push([label, `${value}人`])
      }
    }
    for (const [label, value] of metricValues) {
      const row = document.createElement('div')
      const term = document.createElement('dt')
      term.textContent = label
      const description = document.createElement('dd')
      description.textContent = value
      row.append(term, description)
      metrics.append(row)
    }
    container.append(metrics)

    const simulationNote = document.createElement('p')
    simulationNote.className = 'xiaobai-stop-popup__simulation-note'
    simulationNote.textContent = demand.expected_boarding_count !== undefined
      ? '确定性模型预测，非实测客流'
      : `基于${demand.simulation_count}次仿真`
    container.append(simulationNote)
  } else if (properties.demand_enabled === false) {
    const demandNote = document.createElement('p')
    demandNote.className = 'xiaobai-stop-popup__simulation-note'
    demandNote.textContent = '该线路站点暂未纳入需求预测'
    container.append(demandNote)
  }

  const serviceLabel = document.createElement('span')
  serviceLabel.className = 'xiaobai-stop-popup__service-label'
  serviceLabel.textContent = '服务地点'
  container.append(serviceLabel)

  const serviceList = document.createElement('div')
  serviceList.className = 'xiaobai-stop-popup__services'
  if (properties.served_locations.length === 0) {
    const emptyService = document.createElement('span')
    emptyService.className = 'xiaobai-stop-popup__empty'
    emptyService.textContent = '暂无服务地点'
    serviceList.append(emptyService)
  } else {
    for (const location of properties.served_locations) {
      const serviceTag = document.createElement('span')
      serviceTag.className = [
        'xiaobai-stop-popup__service-tag',
        `xiaobai-stop-popup__service-tag--${location.location_category}`,
      ].join(' ')
      serviceTag.textContent = location.location_name
      serviceList.append(serviceTag)
    }
  }
  container.append(serviceList)

  return container
}

function optionalDataErrorMessage(label: string, error: unknown): string {
  console.error(`${label}加载失败`, error)
  return `${label}加载失败，校园基础地图仍可使用`
}

function createStopTooltip(
  properties: XiaobaiStopProperties,
  demand?: StationDemandRecord,
): HTMLElement {
  const content = document.createElement('span')
  content.textContent = demand
    ? `${properties.stop_name} · ${demand.expected_boarding_count !== undefined ? (demand.effective_expected !== undefined ? '有效期望乘车人数' : '期望乘车人数') : '平均需求'} ${Math.round(demand.mean_demand)}人`
    : properties.demand_enabled === false
      ? `${properties.stop_name} · 暂无预测需求`
      : properties.stop_name
  return content
}

function validateDemandStationMapping(
  dataset: StationDemandDataset,
  stationProperties: Map<string, XiaobaiStopProperties>,
): void {
  const mapStationIds = [...stationProperties.values()]
    .filter((properties) => properties.demand_enabled !== false)
    .map((properties) => properties.stop_id)
    .sort()
  const demandStationIds = [...dataset.metadata.station_ids].sort()
  if (
    mapStationIds.length !== demandStationIds.length ||
    mapStationIds.some((stationId, index) => stationId !== demandStationIds[index])
  ) {
    throw new Error('需求数据 station_id 与地图小白站点无法一一对应')
  }
  for (const records of Object.values(dataset.events)) {
    for (const record of records) {
      const properties = stationProperties.get(record.station_id)
      if (!properties || properties.stop_name !== record.station_name) {
        throw new Error(`需求站点 ${record.station_id} 的名称与地图站点不一致`)
      }
    }
  }
}

function updateDemandDisplay(): void {
  const dataset = demandDataset.value
  const records = currentDemandRecords.value
  const recordsByStation = new Map(
    records?.map((record) => [record.station_id, record] as const) ?? [],
  )

  for (const [stationId, properties] of xiaobaiStopProperties) {
    const demand = recordsByStation.get(stationId)
    const demandMarker = demandMarkers.get(stationId)
    const stopMarker = xiaobaiStopMarkers.get(stationId)
    if (demandMarker) {
      const visible = mapMode.value === 'demand' && Boolean(demand)
      demandMarker.setRadius(
        demand && dataset
          ? getDemandRadius(demand.mean_demand, dataset.metadata.global_max_mean_demand)
          : 7,
      )
      demandMarker.setStyle({
        opacity: visible ? 0.8 : 0,
        fillOpacity: visible && demand ? (demand.mean_demand === 0 ? 0.12 : 0.3) : 0,
      })
    }
    if (stopMarker) {
      stopMarker.setTooltipContent(createStopTooltip(properties, demand))
      stopMarker.setPopupContent(
        createXiaobaiStopPopup(properties, demand, demand ? currentSelection.value : undefined),
      )
      const label = demand
        ? `小白站点：${properties.stop_name}，当前${demand.expected_boarding_count !== undefined ? (demand.effective_expected !== undefined ? '有效期望乘车人数' : '期望乘车人数') : '平均需求'}${demand.mean_demand.toFixed(1)}人`
        : properties.demand_enabled === false
          ? `小白站点：${properties.stop_name}，暂未纳入需求预测`
        : `小白站点：${properties.stop_name}`
      stopMarker.getElement()?.setAttribute('aria-label', label)
    }
  }
}

function routePopup(line: V6ScheduleEvent['lines'][number], event: V6ScheduleEvent): HTMLElement {
  const container = document.createElement('section')
  container.className = 'route-schedule-popup'
  const title = document.createElement('strong')
  title.textContent = `${line.line_id}号线 · ${line.vehicles}辆`
  const period = document.createElement('p')
  period.textContent = `第${event.week}周 · ${weekdayLabel(event.day_of_week)} · ${event.window_start}–${event.window_end}`
  const metrics = document.createElement('p')
  metrics.textContent = `需求 ${line.demand.toFixed(1)}｜能力 ${line.capacity.toFixed(1)}｜缺口 ${line.unmet_demand.toFixed(1)}｜${event.coverage ? '直达需求满足率' : '满足率'} ${(line.fulfillment_rate * 100).toFixed(1)}%`
  container.append(title, period, metrics)
  return container
}

function updateScheduleDisplay(): void {
  const leafletMap = map.value
  const event = currentScheduleEvent.value
  if (!leafletMap) {
    return
  }
  const focusedLine = mapMode.value === 'scheduling' && selectedLine.value !== 'all'
    ? Number(selectedLine.value) as XiaobaiLineId : null
  for (const [id, marker] of xiaobaiStopMarkers) {
    const servesLine = focusedLine !== null && stopsByLine.get(focusedLine)?.has(id)
    marker.setStyle({
      color: servesLine && focusedLine ? routeColors[focusedLine] : cssColor('xiaobai-stop-border'),
      opacity: focusedLine && !servesLine ? 0.24 : 1,
      fillOpacity: focusedLine && !servesLine ? 0.24 : 1,
    })
    marker.setRadius(servesLine ? 7 : 6)
  }
  for (const lineId of [1, 2, 3] as const) {
    const group = routeLayerGroups.get(lineId)
    const visible =
      mapMode.value === 'scheduling' &&
      event !== null &&
      (props.taskMode || event.total_demand > 0) &&
      (selectedLine.value === 'all' || selectedLine.value === String(lineId))
    if (!group) {
      continue
    }
    if (visible && !leafletMap.hasLayer(group)) {
      group.addTo(leafletMap)
    } else if (!visible && leafletMap.hasLayer(group)) {
      group.removeFrom(leafletMap)
    }
    if (!event) {
      continue
    }
    const line = event.lines.find((record) => record.line_id === lineId)
    if (!line) {
      continue
    }
    const weight = vehicleLineWeight(line.vehicles)
    const tooltip = `${lineId}号线 · ${line.vehicles}辆 · 缺口${line.unmet_demand.toFixed(1)} · ${event.coverage ? '直达需求满足率' : '满足率'}${(line.fulfillment_rate * 100).toFixed(1)}%`
    for (const casing of routeCasingLayers.get(lineId) ?? []) {
      casing.setStyle({
        color: '#c43d32',
        weight: weight + 4,
        opacity: line.unmet_demand > 1e-8 ? 0.72 : 0,
      })
    }
    for (const route of routeMainLayers.get(lineId) ?? []) {
      route.setStyle({ color: routeColors[lineId], weight, opacity: 0.82 })
      route.setTooltipContent(tooltip)
      route.bindPopup(routePopup(line, event))
    }
  }
}

function setSelectedWeek(value: number): void {
  selectedWeek.value = value
}

function setSelectedDayOfWeek(value: number): void {
  selectedDayOfWeek.value = value
}

function setSelectedEventTime(value: string): void {
  selectedEventTime.value = value
}

function setMapMode(value: 'demand' | 'scheduling'): void {
  mapMode.value = value
}

function setSelectedScheduleWeek(value: number): void {
  selectedScheduleWeek.value = value
}

function setSelectedScheduleDay(value: number): void {
  selectedScheduleDayOfWeek.value = value
}

function setSelectedWindow(value: string): void {
  selectedWindowStart.value = value
}

function setSelectedLine(value: 'all' | '1' | '2' | '3'): void {
  selectedLine.value = value
}

watch(
  [demandDataset, selectedWeek, selectedDayOfWeek, selectedEventTime, mapMode],
  updateDemandDisplay,
)
watch(
  [
    schedulingDataset,
    selectedScheduleWeek,
    selectedScheduleDayOfWeek,
    selectedWindowStart,
    selectedLine,
    mapMode,
  ],
  updateScheduleDisplay,
)

function locationIcon(category: LocationCategory): L.DivIcon {
  const iconByCategory: Record<LocationCategory, string> = {
    teaching: teachingIconSvg,
    dormitory: dormitoryIconSvg,
    dining: diningIconSvg,
    other: otherIconSvg,
  }

  return L.divIcon({
    className: 'campus-location-icon',
    html: `<span class="location-symbol location-symbol--${category}">${iconByCategory[category]}</span>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
    popupAnchor: [0, -17],
  })
}

function labelPlacement(locationId: string, isCompactViewport: boolean): LabelPlacement {
  if (isCompactViewport && locationId === 'T12') {
    return {
      direction: 'right',
      offset: L.point(8, 0),
    }
  }

  return (
    labelPlacements[locationId] ?? {
      direction: 'right',
      offset: L.point(7, 0),
    }
  )
}

function createPanes(leafletMap: L.Map): void {
  const panes: Array<[string, number]> = [
    ['campus-pane', 100],
    ['road-casing-pane', 180],
    ['road-pane', 200],
    ['route-casing-pane', 230],
    ['route-pane', 240],
    ['node-pane', 300],
    ['location-pane', 400],
    ['location-label-pane', 450],
    ['station-demand-pane', 480],
    ['xiaobai-stops-pane', 500],
  ]

  for (const [name, zIndex] of panes) {
    const pane = leafletMap.createPane(name)
    pane.style.zIndex = String(zIndex)
    if (
      name === 'campus-pane' ||
      name === 'location-label-pane' ||
      name === 'station-demand-pane'
    ) {
      pane.style.pointerEvents = 'none'
    }
  }
}

onMounted(async () => {
  if (!mapContainer.value) {
    errorMessage.value = '地图容器初始化失败'
    isLoading.value = false
    return
  }

  const leafletMap = L.map(mapContainer.value, {
    center: [27.883, 112.861],
    zoom: 16,
    minZoom: 13,
    maxZoom: 20,
    zoomSnap: 0.25,
    zoomControl: false,
    attributionControl: false,
    preferCanvas: true,
    zoomAnimation: false,
    fadeAnimation: false,
    markerZoomAnimation: false,
  })
  map.value = leafletMap
  createPanes(leafletMap)
  L.control.zoom({ position: 'topright' }).addTo(leafletMap)

  try {
    const [locations, roadNodes, roadEdges] = await Promise.all([
      getLocations(),
      getRoadNodes(),
      getRoadEdges(),
    ])
    if (disposed) return
    const isCompactViewport = mapContainer.value.clientWidth <= 640

    L.geoJSON<RoadEdgeProperties>(roadEdges, {
      pane: 'road-casing-pane',
      interactive: false,
      style: {
        color: cssColor('road-border'),
        weight: 7.5,
        opacity: 1,
        lineCap: 'round',
        lineJoin: 'round',
      },
    }).addTo(leafletMap)

    const roadLayer = L.geoJSON<RoadEdgeProperties>(roadEdges, {
      pane: 'road-pane',
      interactive: false,
      style: {
        color: cssColor('road-surface'),
        weight: 4.5,
        opacity: 1,
        lineCap: 'round',
        lineJoin: 'round',
      },
    }).addTo(leafletMap)

    L.geoJSON<RoadEdgeProperties>(roadEdges, {
      pane: 'node-pane',
      style: {
        color: '#000',
        weight: 18,
        opacity: 0,
        lineCap: 'round',
        lineJoin: 'round',
      },
      onEachFeature(feature, layer) {
        layer.bindTooltip(`道路边编号：${escapeHtml(feature.properties.edge_id)}`, {
          sticky: true,
          className: 'map-tooltip',
        })
      },
    }).addTo(leafletMap)

    L.geoJSON<RoadNodeProperties>(roadNodes, {
      pane: 'node-pane',
      pointToLayer(feature, latLng) {
        const isEndpoint = feature.properties.node_type === 'endpoint'
        return L.circleMarker(latLng, {
          pane: 'node-pane',
          radius: isEndpoint ? 4.5 : 2.5,
          color: isEndpoint
            ? cssColor('endpoint-stroke')
            : cssColor('junction-color'),
          weight: isEndpoint ? 1.5 : 1,
          fillColor: isEndpoint
            ? cssColor('endpoint-color')
            : cssColor('junction-color'),
          fillOpacity: isEndpoint ? 1 : 0.75,
        })
      },
      onEachFeature(feature, layer) {
        layer.bindTooltip(
          `<strong>${escapeHtml(feature.properties.node_id)}</strong><br>${escapeHtml(feature.properties.node_type)}`,
          { className: 'map-tooltip' },
        )
      },
    }).addTo(leafletMap)

    const locationLayer = L.geoJSON<LocationProperties>(locations, {
      pane: 'location-pane',
      pointToLayer(feature, latLng) {
        return L.marker(latLng, {
          pane: 'location-pane',
          icon: locationIcon(feature.properties.location_category),
          keyboard: true,
          riseOnHover: true,
          riseOffset: 30,
        })
      },
      onEachFeature(feature, layer) {
        const locationId = escapeHtml(feature.properties.location_id)
        const locationName = escapeHtml(feature.properties.location_name)
        const category = feature.properties.location_category
        const placement = labelPlacement(
          feature.properties.location_id,
          isCompactViewport,
        )

        layer.bindTooltip(locationName, {
          permanent: true,
          direction: placement.direction,
          offset: placement.offset,
          pane: 'location-label-pane',
          className: `location-label location-label--${category}`,
        })
        layer.bindPopup(`<strong>${locationName}</strong><br>地点编号：${locationId}`)
      },
    }).addTo(leafletMap)

    let xiaobaiStopLayer: L.GeoJSON<XiaobaiStopProperties> | null = null
    const optionalErrors: string[] = []
    try {
      const xiaobaiStops = await getXiaobaiStops()
      const demandRenderer = L.svg({
        pane: 'station-demand-pane',
        padding: 0.5,
      })
      L.geoJSON<XiaobaiStopProperties>(xiaobaiStops, {
        pane: 'station-demand-pane',
        pointToLayer(feature, latLng) {
          const marker = L.circleMarker(latLng, {
            pane: 'station-demand-pane',
            radius: 7,
            color: cssColor('station-demand-border'),
            weight: 1.5,
            opacity: 0,
            fillColor: cssColor('station-demand-fill'),
            fillOpacity: 0,
            interactive: false,
            className: 'station-demand-marker',
            renderer: demandRenderer,
          })
          demandMarkers.set(feature.properties.stop_id, marker)
          return marker
        },
      }).addTo(leafletMap)

      const xiaobaiStopRenderer = L.svg({
        pane: 'xiaobai-stops-pane',
        padding: 0.5,
      })
      xiaobaiStopLayer = L.geoJSON<XiaobaiStopProperties>(xiaobaiStops, {
        pane: 'xiaobai-stops-pane',
        pointToLayer(feature, latLng) {
          const marker = L.circleMarker(latLng, {
            pane: 'xiaobai-stops-pane',
            radius: 6,
            color: cssColor('xiaobai-stop-border'),
            weight: 2.5,
            fillColor: cssColor('xiaobai-stop-fill'),
            fillOpacity: 1,
            className: 'xiaobai-stop-marker',
            renderer: xiaobaiStopRenderer,
          })
          xiaobaiStopMarkers.set(feature.properties.stop_id, marker)
          xiaobaiStopProperties.set(feature.properties.stop_id, feature.properties)
          return marker
        },
        onEachFeature(feature, layer) {
          if (layer instanceof L.CircleMarker) {
            layer.on('add', () => {
              const element = layer.getElement()
              element?.setAttribute(
                'aria-label',
                `小白站点：${feature.properties.stop_name}`,
              )
            })
          }
          layer.bindTooltip(createStopTooltip(feature.properties), {
            direction: 'top',
            offset: L.point(0, -7),
            className: 'xiaobai-stop-tooltip',
          })
          layer.bindPopup(createXiaobaiStopPopup(feature.properties), {
            className: 'xiaobai-stop-leaflet-popup',
            offset: L.point(0, -3),
          })
        },
      }).addTo(leafletMap)

      try {
        const dataset = await loadDemandData()
        if (disposed) return
        validateDemandStationMapping(dataset, xiaobaiStopProperties)
        const defaultEvent = dataset.metadata.default_event
        if (!props.taskMode) initializeSelection(defaultEvent.week, defaultEvent.day_of_week, defaultEvent.demand_event_time)
        demandDataset.value = dataset
        updateDemandDisplay()
      } catch (error: unknown) {
        if (props.taskMode) throw error
        console.error('站点需求数据加载失败', error)
        demandErrorMessage.value =
          error instanceof Error
            ? `需求数据加载失败：${error.message}`
            : '需求数据加载失败，校园基础地图仍可使用'
      }
    } catch (error: unknown) {
      if (props.taskMode) throw error
      optionalErrors.push(optionalDataErrorMessage('小白站点数据', error))
      demandErrorMessage.value = '小白站点数据不可用，无法展示站点需求'
    } finally {
      isDemandLoading.value = false
    }
    try {
      const [routes, schedule] = await Promise.all([
        getXiaobaiRoutes(),
        loadSchedulingData(),
      ])
      if (disposed) return
      const layers = createRouteLayers(routes, routeColors)
      for (const id of schedule.metadata.line_ids) stopsByLine.set(id, new Set())
      for (const { properties } of routes.features) {
        const stops = stopsByLine.get(properties.line_id)
        stops?.add(properties.from_station_id)
        stops?.add(properties.to_station_id)
      }
      for (const [id, layer] of layers.routeLayerGroups) routeLayerGroups.set(id, layer)
      for (const [id, lines] of layers.routeMainLayers) routeMainLayers.set(id, lines)
      for (const [id, lines] of layers.routeCasingLayers) routeCasingLayers.set(id, lines)
      if (demandDataset.value) {
        const demandKeys = Object.keys(demandDataset.value.events)
        const scheduleKeys = new Set(Object.keys(schedule.events))
        if (demandKeys.length !== scheduleKeys.size || demandKeys.some(key => !scheduleKeys.has(key))) throw new Error('需求与调度的日期窗口集合不一致')
      }
      const defaultEvent = schedule.metadata.default_event
      initializeSelection(defaultEvent.week, defaultEvent.day_of_week, defaultEvent.window_start)
      schedulingDataset.value = schedule
      updateScheduleDisplay()
    } catch (error: unknown) {
      if (props.taskMode) throw error
      console.error('V6调度地图数据加载失败', error)
      scheduleErrorMessage.value =
        error instanceof Error
          ? `调度数据加载失败：${error.message}`
          : '调度数据加载失败，需求地图仍可使用'
      optionalErrors.push(scheduleErrorMessage.value)
    } finally {
      isScheduleLoading.value = false
    }
    if (pinnedRun && optionalErrors.length) throw new Error(optionalErrors.join('；'))
    warningMessage.value = optionalErrors.join('；')

    const bounds = L.latLngBounds([])
    if (roadLayer.getBounds().isValid()) {
      bounds.extend(roadLayer.getBounds())
    }
    if (locationLayer.getBounds().isValid()) {
      bounds.extend(locationLayer.getBounds())
    }
    if (xiaobaiStopLayer?.getBounds().isValid()) {
      bounds.extend(xiaobaiStopLayer.getBounds())
    }
    if (!bounds.isValid()) {
      throw new Error('地点和道路数据均不包含可显示的有效范围')
    }

    const campusFrameBounds = bounds.pad(0.08)
    L.rectangle(campusFrameBounds, {
      pane: 'campus-pane',
      interactive: false,
      color: cssColor('campus-frame-border'),
      weight: 2,
      fillColor: cssColor('campus-ground'),
      fillOpacity: 1,
    }).addTo(leafletMap)

    const fitPadding = isCompactViewport ? 12 : 44
    leafletMap.fitBounds(campusFrameBounds, {
      paddingTopLeft: [fitPadding, fitPadding],
      paddingBottomRight: [fitPadding, fitPadding],
      maxZoom: 18,
    })
  } catch (error: unknown) {
    console.error('校园地图加载失败', error)
    errorMessage.value =
      error instanceof Error ? error.message : '地图加载失败，请检查数据文件'
    if (!demandErrorMessage.value) {
      demandErrorMessage.value = '基础地图加载失败，无法展示站点需求'
    }
    isDemandLoading.value = false
  } finally {
    isLoading.value = false
  }
})

onBeforeUnmount(() => {
  disposed = true
  map.value?.remove()
  map.value = null
  demandMarkers.clear()
  xiaobaiStopMarkers.clear()
  xiaobaiStopProperties.clear()
  routeLayerGroups.clear()
  routeMainLayers.clear()
  routeCasingLayers.clear()
})
</script>

<template>
  <section class="campus-map" aria-label="湘潭大学校园地图">
    <div v-show="!taskMode || !errorMessage" ref="mapContainer" class="map-canvas" />

    <div v-if="isLoading" class="map-status" role="status">
      <span class="status-mark" aria-hidden="true" />
      <span>地图加载中</span>
    </div>
    <div v-else-if="errorMessage" class="map-status map-status--error" role="alert">
      <strong>地图加载失败</strong>
      <span>{{ pinnedRun ? '本次运行的地图结果暂时无法加载' : errorMessage }}</span>
      <button v-if="pinnedRun || taskMode" type="button" @click="retrySnapshot">重试</button>
    </div>
    <div v-if="warningMessage" class="map-notice" role="status">
      {{ warningMessage }}
    </div>

    <template v-if="!taskMode || !errorMessage">
    <nav class="map-mode-switch" aria-label="地图展示模式">
      <button :class="{ active: mapMode === 'demand' }" type="button" @click="setMapMode('demand')">
        需求预测
      </button>
      <button
        :class="{ active: mapMode === 'scheduling' }"
        type="button"
        :disabled="isScheduleLoading || Boolean(scheduleErrorMessage)"
        @click="setMapMode('scheduling')"
      >
        V6调度
      </button>
    </nav>

    <DemandControlPanel
      v-if="mapMode === 'demand'"
      :is-loading="isDemandLoading"
      :error-message="demandErrorMessage"
      :data-missing="isDemandDataMissing"
      :weeks="demandDataset?.metadata.weeks ?? []"
      :weekdays="demandDataset?.metadata.weekdays ?? []"
      :event-times="demandDataset?.metadata.event_times ?? []"
      :selected-week="selectedWeek"
      :selected-day-of-week="selectedDayOfWeek"
      :selected-event-time="selectedEventTime"
      :summary="currentDemandSummary"
      :deterministic="(demandDataset?.schema_version ?? 1) >= 2"
      @update:selected-week="setSelectedWeek"
      @update:selected-day-of-week="setSelectedDayOfWeek"
      @update:selected-event-time="setSelectedEventTime"
    />

    <V6ScheduleControlPanel
      v-else
      :is-loading="isScheduleLoading"
      :error-message="scheduleErrorMessage"
      :weeks="schedulingDataset?.metadata.weeks ?? []"
      :weekdays="schedulingDataset?.metadata.weekdays ?? []"
      :windows="schedulingDataset?.metadata.windows ?? []"
      :line-ids="schedulingDataset?.metadata.line_ids ?? []"
      :selected-week="selectedScheduleWeek"
      :selected-day-of-week="selectedScheduleDayOfWeek"
      :selected-window-start="selectedWindowStart"
      :selected-line="selectedLine"
      :event="currentScheduleEvent"
      @update:selected-week="setSelectedScheduleWeek"
      @update:selected-day-of-week="setSelectedScheduleDay"
      @update:selected-window-start="setSelectedWindow"
      @update:selected-line="setSelectedLine"
    />

    <aside class="map-legend" aria-label="地图图例">
      <div class="legend-heading">
        <span>MAP KEY</span>
        <h2>图例</h2>
      </div>
      <ul>
        <li><span class="legend-road" />校园道路</li>
        <li><span class="legend-symbol legend-symbol--teaching">教</span>教学地点</li>
        <li><span class="legend-symbol legend-symbol--dormitory">舍</span>宿舍区域</li>
        <li><span class="legend-symbol legend-symbol--dining">餐</span>食堂</li>
        <li><span class="legend-dot legend-dot--junction" />道路交叉节点</li>
        <li><span class="legend-dot legend-dot--endpoint" />道路端点</li>
        <li><span class="legend-stop" />小白站点</li>
        <li v-if="mapMode === 'demand'"><span class="legend-demand" />{{ demandDataset?.schema_version === 3 ? '站点有效期望乘车人数' : ((demandDataset?.schema_version ?? 1) >= 2 ? '站点期望乘车人数' : '站点平均需求') }}</li>
        <template v-else>
          <li><span class="legend-route legend-route--1" />1号线</li>
          <li><span class="legend-route legend-route--2" />2号线</li>
          <li><span class="legend-route legend-route--3" />3号线</li>
          <li><span class="legend-route-shortage" />存在需求缺口</li>
        </template>
      </ul>
    </aside>
    </template>
  </section>
</template>

<style scoped>
.campus-map {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: var(--map-background);
}

.map-canvas {
  width: 100%;
  height: 100%;
  background-color: var(--map-background);
}

.map-mode-switch {
  position: absolute;
  z-index: 860;
  top: 6.15rem;
  left: 1.25rem;
  display: grid;
  grid-template-columns: 1fr 1fr;
  width: 15.5rem;
  padding: 0.25rem;
  border: 1px solid var(--panel-border);
  border-radius: 8px;
  background: var(--panel-background);
  box-shadow: var(--panel-shadow);
}

.map-mode-switch button {
  border: 0;
  border-radius: 5px;
  padding: 0.42rem 0.6rem;
  background: transparent;
  color: var(--muted-text);
  cursor: pointer;
  font-size: 0.69rem;
  font-weight: 750;
}

.map-mode-switch button.active {
  background: var(--teaching-color);
  color: #fff;
}

.map-mode-switch button:disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.map-status {
  position: absolute;
  z-index: 700;
  top: 50%;
  left: 50%;
  display: flex;
  align-items: center;
  gap: 0.6rem;
  max-width: min(28rem, calc(100% - 2rem));
  padding: 0.75rem 1rem;
  transform: translate(-50%, -50%);
  border: 1px solid var(--panel-border);
  border-radius: 8px;
  background: var(--panel-background);
  color: var(--text-color);
  font-size: 0.82rem;
}

.status-mark {
  width: 0.65rem;
  height: 0.65rem;
  border: 2px solid var(--teaching-color);
  border-radius: 50%;
}

.map-status--error {
  border-color: var(--error-border);
  color: var(--error-color);
}

.map-notice {
  position: absolute;
  z-index: 700;
  top: 1rem;
  left: 50%;
  max-width: min(32rem, calc(100% - 16rem));
  padding: 0.48rem 0.7rem;
  transform: translateX(-50%);
  border: 1px solid var(--warning-border);
  border-radius: 7px;
  background: var(--warning-background);
  color: var(--warning-color);
  font-size: 0.72rem;
  text-align: center;
}

.map-legend {
  position: absolute;
  z-index: 600;
  right: 1rem;
  bottom: 1rem;
  width: 11.4rem;
  padding: 0.75rem 0.85rem 0.8rem;
  border: 1px solid var(--panel-border);
  border-radius: 10px;
  background: var(--panel-background);
  box-shadow: var(--panel-shadow);
  color: var(--text-color);
}

.legend-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 0.55rem;
  border-bottom: 1px solid var(--soft-divider);
  padding-bottom: 0.4rem;
}

.legend-heading span {
  color: var(--muted-text);
  font-size: 0.58rem;
  font-weight: 800;
  letter-spacing: 0.18em;
}

.map-legend h2 {
  margin: 0;
  font-size: 0.82rem;
}

.map-legend ul {
  display: grid;
  gap: 0.42rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.map-legend li {
  display: flex;
  align-items: center;
  gap: 0.55rem;
  font-size: 0.72rem;
  white-space: nowrap;
}

.legend-road {
  position: relative;
  width: 1.15rem;
  height: 7px;
  border-radius: 4px;
  background: var(--road-border);
}

.legend-road::after {
  position: absolute;
  top: 2px;
  right: 0;
  bottom: 2px;
  left: 0;
  border-radius: 3px;
  background: var(--road-surface);
  content: "";
}

.legend-symbol {
  display: grid;
  width: 1.15rem;
  height: 1.15rem;
  place-items: center;
  border: 2px solid var(--location-marker-outline);
  background: var(--teaching-color);
  box-shadow: 0 1px 3px rgba(36, 73, 69, 0.24);
  color: #fff;
  font-size: 0.55rem;
  font-weight: 800;
  line-height: 1;
}

.legend-symbol--teaching {
  border-radius: 5px;
}

.legend-symbol--dormitory {
  border-radius: 3px;
  background: var(--dormitory-color);
  clip-path: polygon(50% 0, 95% 25%, 95% 75%, 50% 100%, 5% 75%, 5% 25%);
}

.legend-symbol--dining {
  background: var(--dining-color);
  border-radius: 50%;
}

.legend-dot {
  box-sizing: border-box;
  width: 0.55rem;
  height: 0.55rem;
  margin: 0 0.3rem;
  border-radius: 50%;
}

.legend-dot--junction {
  background: var(--junction-color);
}

.legend-dot--endpoint {
  border: 1.5px solid var(--endpoint-stroke);
  background: var(--endpoint-color);
}

.legend-stop {
  box-sizing: border-box;
  width: 0.72rem;
  height: 0.72rem;
  margin: 0 0.215rem;
  border: 2px solid var(--xiaobai-stop-border);
  border-radius: 50%;
  background: var(--xiaobai-stop-fill);
  box-shadow: 0 0 0 1px rgba(255, 253, 247, 0.9);
}

.legend-demand {
  box-sizing: border-box;
  width: 1.1rem;
  height: 1.1rem;
  margin: 0 0.025rem;
  border: 1.5px solid var(--station-demand-border);
  border-radius: 50%;
  background: var(--station-demand-legend-fill);
  box-shadow: inset 0 0 0 4px var(--panel-background-solid);
}

.legend-route,
.legend-route-shortage {
  width: 1.25rem;
  height: 5px;
  border-radius: 3px;
}

.legend-route--1 { background: var(--route-line-1); }
.legend-route--2 { background: var(--route-line-2); }
.legend-route--3 { background: var(--route-line-3); }
.legend-route-shortage {
  height: 8px;
  border-top: 2px solid var(--error-color);
  border-bottom: 2px solid var(--error-color);
  background: var(--route-line-1);
}

@media (max-width: 640px) {
  .map-mode-switch {
    top: 5rem;
    right: 0.65rem;
    left: 0.65rem;
    width: auto;
  }
  .map-legend {
    right: 0.65rem;
    bottom: 0.65rem;
    width: 9.6rem;
    padding: 0.65rem 0.72rem 0.7rem;
  }

  .map-legend li {
    gap: 0.45rem;
    font-size: 0.67rem;
  }

  .map-notice {
    top: 16.8rem;
    max-width: calc(100% - 1.3rem);
  }
}
</style>
