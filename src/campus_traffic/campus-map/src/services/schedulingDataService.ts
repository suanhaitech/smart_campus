import { loadJson } from './mapDataService'
import type {
  V6LineSchedule,
  V6ScheduleEvent,
  V6SchedulingDataset,
  V6ShortGapTransition,
} from '../types/scheduling'

const LINE_IDS = [1, 2, 3] as const
import { SERVICE_WINDOWS, OLD_WINDOWS, LEGACY_WINDOWS, validCalendar } from './displayContracts'

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function finiteNonNegative(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
}

function integerArray(value: unknown, length: number): value is number[] {
  return Array.isArray(value) && value.length === length && value.every(Number.isInteger)
}

export function createSchedulingEventKey(
  week: number,
  dayOfWeek: number,
  windowStart: string,
): string {
  return `${week}|${dayOfWeek}|${windowStart}`
}

function validateLine(value: unknown, key: string, minimum: number): V6LineSchedule {
  if (!isObject(value) || !LINE_IDS.includes(value.line_id as 1 | 2 | 3)) {
    throw new Error(`调度事件 ${key} 包含非法线路`)
  }
  for (const field of [
    'route_length_m',
    'demand',
    'capacity',
    'served_demand',
    'unmet_demand',
    'fulfillment_rate',
    'baseline_unmet_demand',
  ]) {
    if (!finiteNonNegative(value[field])) {
      throw new Error(`调度事件 ${key} 的线路字段 ${field} 非法`)
    }
  }
  if (
    !Number.isInteger(value.vehicles) ||
    Number(value.vehicles) < minimum ||
    Number(value.fulfillment_rate) > 1 + 1e-10 ||
    Number(value.unmet_demand) > Number(value.baseline_unmet_demand) + 1e-8 ||
    Math.abs(Number(value.served_demand) + Number(value.unmet_demand) - Number(value.demand)) > 1e-8
  ) {
    throw new Error(`调度事件 ${key} 的线路供需或车辆配置非法`)
  }
  return value as unknown as V6LineSchedule
}

function validateTransition(value: unknown, key: string): V6ShortGapTransition {
  if (
    !isObject(value) ||
    value.from_window_start !== '18:20' ||
    value.from_window_end !== '18:50' ||
    value.to_window_start !== '19:00' ||
    value.to_window_end !== '19:30' ||
    value.gap_start !== '18:50' ||
    value.gap_end !== '19:00' ||
    value.gap_duration_minutes !== 10 ||
    !integerArray(value.from_allocation, 3) ||
    !integerArray(value.to_allocation, 3) ||
    !Number.isInteger(value.entered_vehicles) ||
    !Number.isInteger(value.exited_vehicles) ||
    Number(value.entered_vehicles) < 0 || Number(value.exited_vehicles) < 0 ||
    !Number.isInteger(value.reassigned_vehicles) ||
    !Number.isInteger(value.max_reassigned_vehicles) ||
    Number(value.reassigned_vehicles) > Number(value.max_reassigned_vehicles) ||
    value.constraint_valid !== true ||
    typeof value.constraint_binding !== 'boolean'
  ) {
    throw new Error(`调度事件 ${key} 的短间隔记录非法`)
  }
  return value as unknown as V6ShortGapTransition
}

export function validateSchedulingDataset(value: unknown): V6SchedulingDataset {
  if (!isObject(value) || value.schema_version !== 3) {
    throw new Error('V6调度数据schema_version非法')
  }
  if (!isObject(value.metadata) || !isObject(value.events)) {
    throw new Error('V6调度数据缺少metadata或events')
  }
  const metadata = value.metadata
  const windows = Array.isArray(metadata.windows) ? metadata.windows.map((window) =>
    isObject(window) ? `${window.start}|${window.end}` : '') : []
  const supportedWindows = [SERVICE_WINDOWS, OLD_WINDOWS, LEGACY_WINDOWS].some((expected) =>
    expected.length === windows.length && expected.every((window, index) => window === windows[index]))
  const weeks = metadata.weeks as number[], weekdays = metadata.weekdays as number[]
  if (![weeks, weekdays].every(values => Array.isArray(values) && values.length > 0 && values.every(Number.isInteger) && new Set(values).size === values.length)) throw new Error('调度日期集合非法')
  if (!validCalendar(weeks, weekdays, windows.length)) throw new Error('调度日历与运营窗口不匹配')
  const expectedDays = weeks.length * weekdays.length
  const expectedEventCount = expectedDays * windows.length
  const expectedKeys = new Set(weeks.flatMap(week => weekdays.flatMap(day => windows.map(window => `${week}|${day}|${window.split('|')[0]}`))))
  if (
    metadata.model_version !== 'v6' || metadata.solution_type !== 'ga' ||
    metadata.event_count !== expectedEventCount ||
    metadata.line_record_count !== expectedEventCount * 3 ||
    metadata.transition_count !== expectedDays ||
    !Number.isInteger(metadata.fleet_limit) || Number(metadata.fleet_limit) < 3 * Number(metadata.min_vehicles_per_line) ||
    !Number.isInteger(metadata.min_vehicles_per_line) || Number(metadata.min_vehicles_per_line) < 1 ||
    !['vehicle_capacity', 'average_speed_kmh', 'window_duration_hours'].every(field => typeof metadata[field] === 'number' && Number.isFinite(metadata[field]) && Number(metadata[field]) > 0) ||
    !supportedWindows
  ) {
    throw new Error('V6调度数据元数据不符合正式实验契约')
  }
  const entries = Object.entries(value.events)
  if (entries.length !== expectedEventCount) {
    throw new Error(`V6调度数据必须包含${expectedEventCount}个窗口`)
  }
  let transitions = 0
  for (const [key, rawEvent] of entries) {
    if (!expectedKeys.has(key) || !isObject(rawEvent) || !Array.isArray(rawEvent.lines) || rawEvent.lines.length !== 3) {
      throw new Error(`调度事件 ${key} 的线路记录不完整`)
    }
    if (
      key !== createSchedulingEventKey(
        Number(rawEvent.week),
        Number(rawEvent.day_of_week),
        String(rawEvent.window_start),
      ) ||
      !windows.includes(`${rawEvent.window_start}|${rawEvent.window_end}`) ||
      (typeof rawEvent.ga_vehicle_hours_gap !== 'number' || !Number.isFinite(rawEvent.ga_vehicle_hours_gap) || rawEvent.ga_vehicle_hours_gap < -1e-8) ||
      !finiteNonNegative(rawEvent.total_demand) ||
      !['vehicle_hours','exact_vehicle_hours','saved_vehicle_hours','saving_rate'].every(name => finiteNonNegative(rawEvent[name])) ||
      typeof rawEvent.is_ga_optimal !== 'boolean'
    ) {
      throw new Error(`调度事件 ${key} 的主键或汇总字段非法`)
    }
    for (const name of ['active_vehicles','idle_vehicles']) {
      if (!Number.isInteger(rawEvent[name]) || Number(rawEvent[name]) < 0) throw new Error('投入或待命车辆非法')
    }
    const short = ['18:20','19:00'].includes(String(rawEvent.window_start))
    const unitStarts = short ? ['18:20','19:00'] : [String(rawEvent.window_start)]
    const unit = unitStarts.map(start => (value.events as Record<string, Record<string, unknown>>)[createSchedulingEventKey(Number(rawEvent.week),Number(rawEvent.day_of_week),start)])
    const gap = unit.reduce<number>((sum,e) => sum+Number(e?.vehicle_hours)-Number(e?.exact_vehicle_hours),0)
    const hours = Number(rawEvent.active_vehicles)*Number(metadata.window_duration_hours)
    const full = Number(metadata.fleet_limit)*Number(metadata.window_duration_hours)
    if (!Number.isFinite(gap) || gap < -1e-8 || Math.abs(Number(rawEvent.ga_vehicle_hours_gap)-gap)>1e-8 || rawEvent.is_ga_optimal !== (Math.abs(gap)<=1e-10) || rawEvent.optimization_scope !== (short ? 'short_gap_pair' : 'window') || Math.abs(Number(rawEvent.vehicle_hours)-hours)>1e-8 || Math.abs(Number(rawEvent.saved_vehicle_hours)-(full-hours))>1e-8 || Math.abs(Number(rawEvent.saving_rate)-(full-hours)/full)>1e-8) throw new Error('车时或优化单元不一致')
    const lines = rawEvent.lines.map((line) => validateLine(line, key, Number(metadata.min_vehicles_per_line)))
    for (const line of lines) {
      const capacity = Number(metadata.vehicle_capacity)*line.vehicles*Number(metadata.window_duration_hours)*Number(metadata.average_speed_kmh)/(line.route_length_m/1000)
      if (line.route_length_m <= 0 || Math.abs(line.capacity-capacity)>1e-8 || Math.abs(line.served_demand-Math.min(line.demand,capacity))>1e-8 || Math.abs(line.unmet_demand-Math.max(0,line.demand-capacity))>1e-8) throw new Error('线路运力不一致')
    }
    if ('coverage' in rawEvent) {
      const cov = rawEvent.coverage
      const served = lines.reduce((sum, line) => sum + line.served_demand, 0)
      const unmet = lines.reduce((sum, line) => sum + line.unmet_demand, 0)
      if (!isObject(cov)) throw new Error('缺少覆盖指标')
      for (const key of ['direct_demand', 'uncovered_demand', 'effective_demand', 'direct_coverage_rate', 'direct_fulfillment_rate', 'overall_fulfillment_rate', 'overall_unmet_demand', 'same_stop_excluded']) {
        if (!finiteNonNegative(cov[key])) throw new Error('覆盖指标非法')
      }
      const direct = Number(cov.direct_demand), effective = Number(cov.effective_demand), uncovered = Number(cov.uncovered_demand)
      if (Math.abs(direct - Number(rawEvent.total_demand)) > 1e-7 || Math.abs(direct - served - unmet) > 1e-7 ||
          Math.abs(effective - direct - uncovered) > 1e-7 || Math.abs(Number(cov.overall_unmet_demand) - unmet - uncovered) > 1e-7 ||
          Math.abs(Number(cov.overall_fulfillment_rate) - (effective ? served / effective : 1)) > 1e-7 ||
          Math.abs(Number(cov.direct_fulfillment_rate) - (direct ? served / direct : 1)) > 1e-7 ||
          Math.abs(Number(cov.direct_coverage_rate) - (effective ? direct / effective : 1)) > 1e-7 || cov.no_effective_demand !== (effective === 0)) {
        throw new Error('覆盖指标不守恒')
      }
    }
    if (
      new Set(lines.map((line) => line.line_id)).size !== 3 ||
      lines.reduce((sum, line) => sum + line.vehicles, 0) !== rawEvent.active_vehicles || Number(rawEvent.active_vehicles) + Number(rawEvent.idle_vehicles) !== metadata.fleet_limit ||
      Math.abs(lines.reduce((sum, line) => sum + line.demand, 0) - Number(rawEvent.total_demand)) > 1e-8
    ) {
      throw new Error(`调度事件 ${key} 的线路汇总不守恒`)
    }
    if (['18:20', '19:00'].includes(String(rawEvent.window_start)) !== ('short_gap_transition' in rawEvent)) throw new Error('短间隔窗口与记录不匹配')
    if ('short_gap_transition' in rawEvent) {
      const transition = validateTransition(rawEvent.short_gap_transition, key)
      const delta = transition.to_allocation.map((count,index) => count-transition.from_allocation[index])
      const increases = delta.reduce((sum,n) => sum+Math.max(n,0),0)
      const decreases = delta.reduce((sum,n) => sum+Math.max(-n,0),0)
      const moved = Math.min(increases,decreases)
      if (transition.entered_vehicles !== Math.max(increases-decreases,0) || transition.exited_vehicles !== Math.max(decreases-increases,0)) throw new Error('上线与退出记账不一致')
      if (moved !== transition.reassigned_vehicles || transition.constraint_binding !== (moved === transition.max_reassigned_vehicles)) throw new Error('调换记录不一致')
      for (const [start, allocation] of [['18:20', transition.from_allocation], ['19:00', transition.to_allocation]] as const) {
        const other = value.events[createSchedulingEventKey(Number(rawEvent.week), Number(rawEvent.day_of_week), start)] as { lines: V6LineSchedule[] }
        if (!other || other.lines.some((line, index) => line.vehicles !== allocation[index])) throw new Error('调换与窗口方案不一致')
      }
      transitions += 1
    }
  }
  if (transitions !== expectedDays * 2) {
    throw new Error('V6调度数据必须为每天的两个相邻窗口提供短间隔记录')
  }
  return value as unknown as V6SchedulingDataset
}

export async function loadSchedulingData(): Promise<V6SchedulingDataset> {
  return validateSchedulingDataset(await loadJson<unknown>('v6-scheduling.json'))
}

export function getSchedulingEvent(
  dataset: V6SchedulingDataset,
  week: number,
  dayOfWeek: number,
  windowStart: string,
): V6ScheduleEvent | undefined {
  return dataset.events[createSchedulingEventKey(week, dayOfWeek, windowStart)]
}

export function vehicleLineWeight(vehicles: number): number {
  if (!Number.isFinite(vehicles)) {
    throw new Error('车辆数必须是有限数值')
  }
  const bounded = Math.min(22, Math.max(4, vehicles))
  return 4 + ((bounded - 4) / 18) * 8
}
