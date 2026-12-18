import { loadJson } from './mapDataService'
import type {
  DemandEventSummary,
  StationDemandDataset,
  StationDemandRecord,
} from '../types/demand'

export const MIN_DEMAND_RADIUS = 7
export const MAX_DEMAND_RADIUS = 26
import { SERVICE_EVENT_TIMES, LEGACY_EVENT_TIMES, validCalendar } from './displayContracts'
import { demandFileName } from './snapshotService'

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isFiniteNonNegative(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

function requireUniqueNumberArray(value: unknown, label: string): number[] {
  if (
    !Array.isArray(value) ||
    value.some((item) => !Number.isInteger(item)) ||
    new Set(value).size !== value.length
  ) {
    throw new Error(`需求数据 ${label} 必须是不重复的整数数组`)
  }
  return value as number[]
}

function requireUniqueStringArray(value: unknown, label: string): string[] {
  if (
    !Array.isArray(value) ||
    value.some((item) => typeof item !== 'string' || item.length === 0) ||
    new Set(value).size !== value.length
  ) {
    throw new Error(`需求数据 ${label} 必须是不重复的非空字符串数组`)
  }
  return value as string[]
}

function validateRecord(
  value: unknown,
  eventKey: string,
  expectedSimulationCount: number,
  deterministic = false,
  coverage = false,
): StationDemandRecord {
  if (!isObject(value)) {
    throw new Error(`需求事件 ${eventKey} 包含非法站点记录`)
  }
  const stationId = value.station_id
  const stationName = value.station_name
  const meanDemand = value.mean_demand
  const p05Demand = value.p05_demand
  const p50Demand = value.p50_demand
  const p95Demand = value.p95_demand
  const simulationCount = value.simulation_count
  if (typeof stationId !== 'string' || !stationId || typeof stationName !== 'string' || !stationName) {
    throw new Error(`需求事件 ${eventKey} 包含缺少站点ID或名称的记录`)
  }
  if (deterministic) {
    if (!isFiniteNonNegative(value.expected_boarding_count) || !Number.isInteger(value.predicted_boarding_count) || Number(value.predicted_boarding_count) < 0) {
      throw new Error(`需求事件 ${eventKey} 包含非法确定性预测`)
    }
    if (coverage) {
      for (const suffix of ['expected', 'predicted']) {
        const values = ['direct', 'uncovered', 'same_stop_excluded'].map((status) => value[`${status}_${suffix}`])
        const total = suffix === 'expected' ? value.expected_boarding_count : value.predicted_boarding_count
        if (values.some((x) => !isFiniteNonNegative(x) || (suffix === 'predicted' && !Number.isInteger(x))) ||
            Math.abs(values.reduce<number>((a, b) => a + Number(b), 0) - Number(total)) > 1e-7 ||
            !isFiniteNonNegative(value[`effective_${suffix}`]) ||
            Math.abs(Number(value[`effective_${suffix}`]) - Number(values[0]) - Number(values[1])) > 1e-7) {
          throw new Error('覆盖需求分解不守恒')
        }
      }
    }
    return { ...value, mean_demand: coverage ? value.effective_expected : value.expected_boarding_count } as StationDemandRecord
  }
  if (
    !isFiniteNonNegative(meanDemand) ||
    !isFiniteNonNegative(p05Demand) ||
    !isFiniteNonNegative(p50Demand) ||
    !isFiniteNonNegative(p95Demand)
  ) {
    throw new Error(`需求事件 ${eventKey} 包含空值、负数或非有限需求`)
  }
  if (!(p05Demand <= p50Demand && p50Demand <= p95Demand)) {
    throw new Error(`需求事件 ${eventKey} 包含非法分位数顺序`)
  }
  if (simulationCount !== expectedSimulationCount) {
    throw new Error(`需求事件 ${eventKey} 的仿真次数不是${expectedSimulationCount}`)
  }
  return value as unknown as StationDemandRecord
}

export function createDemandEventKey(
  week: number,
  dayOfWeek: number,
  eventTime: string,
): string {
  return `${week}|${dayOfWeek}|${eventTime}`
}

export function validateDemandDataset(value: unknown): StationDemandDataset {
  if (!isObject(value) || ![1, 2, 3].includes(Number(value.schema_version))) {
    throw new Error('需求数据 schema_version 非法')
  }
  if (!isObject(value.metadata) || !isObject(value.events)) {
    throw new Error('需求数据缺少 metadata 或 events')
  }
  const metadata = value.metadata
  const deterministic = Number(value.schema_version) >= 2
  const weeks = requireUniqueNumberArray(metadata.weeks, 'weeks')
  const weekdays = requireUniqueNumberArray(metadata.weekdays, 'weekdays')
  const eventTimes = requireUniqueStringArray(metadata.event_times, 'event_times')
  const stationIds = requireUniqueStringArray(metadata.station_ids, 'station_ids')
  const simulationCount = metadata.simulation_count
  const eventCount = weeks.length * weekdays.length * eventTimes.length
  const validTimes = [SERVICE_EVENT_TIMES, SERVICE_EVENT_TIMES.slice(0, -1), LEGACY_EVENT_TIMES].some((times) =>
    times.length === eventTimes.length && times.every((time, index) => time === eventTimes[index]))
  if (
    !validCalendar(weeks, weekdays, eventTimes.length) ||
    !validTimes ||
    stationIds.length < 1 ||
    metadata.record_count !== eventCount * stationIds.length ||
    metadata.event_count !== eventCount ||
    (deterministic
      ? metadata.demand_basis !== 'deterministic' || !isFiniteNonNegative(metadata.global_max_expected_boarding_count)
      : !Number.isInteger(simulationCount) || Number(simulationCount) < 1 || !isFiniteNonNegative(metadata.global_max_mean_demand))
  ) {
    throw new Error('需求数据元数据规模不符合学期日历、运营时段或站点契约')
  }
  if (!isObject(metadata.default_event)) {
    throw new Error('需求数据缺少默认事件')
  }

  const stationIdSet = new Set(stationIds)
  const eventEntries = Object.entries(value.events)
  if (eventEntries.length !== eventCount) {
    throw new Error(`需求数据必须包含${eventCount}个事件`)
  }
  const expectedEventKeys = new Set(
    weeks.flatMap((week) =>
      weekdays.flatMap((day) =>
        eventTimes.map((eventTime) => createDemandEventKey(week, day, eventTime)),
      ),
    ),
  )
  if (
    eventEntries.some(([eventKey]) => !expectedEventKeys.has(eventKey)) ||
    expectedEventKeys.size !== eventEntries.length
  ) {
    throw new Error('需求数据事件键不完整或包含未知组合')
  }
  let observedMax = 0
  for (const [eventKey, rawRecords] of eventEntries) {
    if (!Array.isArray(rawRecords) || rawRecords.length !== stationIds.length) {
      throw new Error(`需求事件 ${eventKey} 未完整包含全部站点`)
    }
    const records = rawRecords.map((record) =>
      validateRecord(record, eventKey, Number(simulationCount), deterministic, value.schema_version === 3),
    )
    const recordIds = new Set(records.map((record) => record.station_id))
    if (
      recordIds.size !== stationIds.length ||
      [...recordIds].some((stationId) => !stationIdSet.has(stationId))
    ) {
      throw new Error(`需求事件 ${eventKey} 的站点ID不完整或未知`)
    }
    observedMax = Math.max(observedMax, ...records.map((record) => record.mean_demand))
  }
  const declaredMax = deterministic ? metadata.global_max_expected_boarding_count : metadata.global_max_mean_demand
  if (Math.abs(observedMax - Number(declaredMax)) > 1e-9) {
    throw new Error('需求数据全局最大需求与记录不一致')
  }
  const defaultEvent = metadata.default_event
  const defaultKey = createDemandEventKey(
    Number(defaultEvent.week),
    Number(defaultEvent.day_of_week),
    String(defaultEvent.demand_event_time),
  )
  if (!(defaultKey in value.events)) {
    throw new Error('需求数据默认事件不存在')
  }
  if (deterministic) {
    return { ...value, metadata: { ...metadata, global_max_mean_demand: declaredMax },
      events: Object.fromEntries(eventEntries.map(([key, records]) => [key, (records as unknown[]).map((record) => validateRecord(record, key, 0, true, value.schema_version === 3))])) } as StationDemandDataset
  }
  return value as unknown as StationDemandDataset
}

export async function loadDemandData(): Promise<StationDemandDataset> {
  return validateDemandDataset(await loadJson<unknown>(await demandFileName()))
}

export function getDemandByEvent(
  dataset: StationDemandDataset,
  week: number,
  dayOfWeek: number,
  eventTime: string,
): StationDemandRecord[] | undefined {
  return dataset.events[createDemandEventKey(week, dayOfWeek, eventTime)]
}

export function getDemandRadius(
  demand: number,
  globalMaxDemand: number,
  minRadius = MIN_DEMAND_RADIUS,
  maxRadius = MAX_DEMAND_RADIUS,
): number {
  if (!Number.isFinite(demand) || demand < 0) {
    throw new Error('需求人数必须为非负有限数值')
  }
  if (!Number.isFinite(globalMaxDemand) || globalMaxDemand < 0) {
    throw new Error('全局最大需求必须为非负有限数值')
  }
  if (minRadius < 0 || maxRadius < minRadius) {
    throw new Error('需求圆半径范围非法')
  }
  if (globalMaxDemand === 0) {
    return minRadius
  }
  const ratio = Math.min(1, demand / globalMaxDemand)
  return minRadius + (maxRadius - minRadius) * Math.sqrt(ratio)
}

export function getEventSummary(records: StationDemandRecord[]): DemandEventSummary {
  const totalMeanDemand = records.reduce((sum, record) => sum + record.mean_demand, 0)
  const highestDemandStation = records.reduce<StationDemandRecord | null>(
    (highest, record) =>
      highest === null || record.mean_demand > highest.mean_demand ? record : highest,
    null,
  )
  const isZeroDemand = totalMeanDemand === 0
  const coverage = records.every((record) => record.effective_expected !== undefined)
    ? Object.fromEntries(['expected_boarding_count', 'predicted_boarding_count', 'direct_predicted', 'uncovered_predicted', 'same_stop_excluded_predicted', 'effective_predicted']
      .map((key) => [key, records.reduce((sum, record) => sum + Number((record as unknown as Record<string, number>)[key]), 0)])) : undefined
  return {
    ...(coverage ? {coverage} : {}),
    totalMeanDemand,
    highestDemandStation: isZeroDemand ? null : highestDemandStation,
    isZeroDemand,
  }
}

export function weekdayLabel(dayOfWeek: number): string {
  const labels: Record<number, string> = {
    1: '星期一',
    2: '星期二',
    3: '星期三',
    4: '星期四',
    5: '星期五',
  }
  return labels[dayOfWeek] ?? `星期${dayOfWeek}`
}
