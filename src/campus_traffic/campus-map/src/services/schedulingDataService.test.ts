import { describe, expect, it } from 'vitest'
import {
  createSchedulingEventKey,
  getSchedulingEvent,
  validateSchedulingDataset,
  vehicleLineWeight,
} from './schedulingDataService'

function dataset(fall = false): unknown {
  const events: Record<string, unknown> = {}
  const windows = [
    ['07:30', '08:00'],
    ['09:40', '10:10'],
    ['11:50', '12:20'],
    ['14:00', '14:30'],
    ['16:10', '16:40'],
    ['18:20', '18:50'],
    ['19:00', '19:30'],
    ['21:10', '21:40'],
  ]
  const first = fall ? 2 : 1
  if (fall) windows.push(['22:05', '22:35'])
  for (let week = first; week <= 18; week += 1) {
    for (let day = 1; day <= 5; day += 1) {
      const transition = {
        from_window_start: '18:20', from_window_end: '18:50',
        to_window_start: '19:00', to_window_end: '19:30',
        gap_start: '18:50', gap_end: '19:00', gap_duration_minutes: 10,
        from_allocation: [8, 8, 8], to_allocation: [8, 8, 8],
        entered_vehicles: 0, exited_vehicles: 0, reassigned_vehicles: 0, max_reassigned_vehicles: 2,
        constraint_valid: true, constraint_binding: false,
      }
      for (const [start, end] of windows) {
        events[createSchedulingEventKey(week, day, start)] = {
          week, day_of_week: day, window_start: start, window_end: end,
          total_demand: 30, active_vehicles: 24, idle_vehicles: 6,
          vehicle_hours: 12, exact_vehicle_hours: 12, saved_vehicle_hours: 3, saving_rate: .2,
          optimization_scope: ['18:20','19:00'].includes(start) ? 'short_gap_pair' : 'window',
          ga_vehicle_hours_gap: 0, is_ga_optimal: true,
          lines: [1, 2, 3].map((lineId) => ({
            line_id: lineId, route_length_m: 1000, demand: 10, vehicles: 8,
            capacity: 1920, baseline_unmet_demand: 0, served_demand: 10, unmet_demand: 0, fulfillment_rate: 1,
          })),
          ...(start === '18:20' || start === '19:00'
            ? { short_gap_transition: transition }
            : {}),
        }
      }
    }
  }
  return {
    schema_version: 3,
    metadata: {
      source_run_id: 'test', model_version: 'v6', solution_type: 'ga',
      weeks: Array.from({ length: 19 - first }, (_, index) => index + first),
      weekdays: [1, 2, 3, 4, 5],
      windows: windows.map(([start, end]) => ({ start, end })),
      line_ids: [1, 2, 3], event_count: fall ? 765 : 720, line_record_count: fall ? 2295 : 2160,
      transition_count: fall ? 85 : 90, fleet_limit: 30, min_vehicles_per_line: 4,
      vehicle_capacity: 16, average_speed_kmh: 30, window_duration_hours: 0.5,
      default_event: { week: first, day_of_week: 1, window_start: '07:30' },
    },
    events,
  }
}

describe('V6 scheduling data', () => {
  it('validates and performs O(1) event lookup', () => {
    const fall = validateSchedulingDataset(dataset(true))
    expect(getSchedulingEvent(fall, 18, 5, '22:05')?.window_end).toBe('22:35')
    expect(Object.keys(fall.events)).toHaveLength(765)
    const valid = validateSchedulingDataset(dataset())
    expect(getSchedulingEvent(valid, 3, 2, '18:20')?.lines[0].vehicles).toBe(8)
    expect(getSchedulingEvent(valid, 3, 2, '18:20')?.short_gap_transition).toBeDefined()
    expect(getSchedulingEvent(valid, 3, 2, '07:30')?.short_gap_transition).toBeUndefined()
    const current = dataset() as { metadata: Record<string, unknown>; events: Record<string, unknown> }
    const windows = (current.metadata.windows as { start: string }[]).filter((window) =>
      !['12:20', '12:50', '19:30'].includes(window.start))
    current.metadata.windows = windows
    current.metadata.event_count = 720
    current.metadata.line_record_count = 2160
    current.events = Object.fromEntries(Object.entries(current.events).filter(([key]) =>
      windows.some((window) => key.endsWith(`|${window.start}`))))
    expect(Object.keys(validateSchedulingDataset(current).events)).toHaveLength(720)
  })

  it('keeps uncovered demand in the overall fulfillment denominator', () => {
    const value = dataset() as { schema_version: number; events: Record<string, Record<string, unknown>> }
    value.schema_version = 3
    const coverage = { direct_demand: 30, uncovered_demand: 10, effective_demand: 40,
      direct_coverage_rate: .75, direct_fulfillment_rate: 1, overall_fulfillment_rate: .75,
      overall_unmet_demand: 10, same_stop_excluded: 5, no_effective_demand: false }
    const covered = { ...value, events: Object.fromEntries(Object.entries(value.events).map(([key, event]) =>
      [key, { ...event, coverage: { ...coverage } }])) }
    expect(validateSchedulingDataset(covered).events['1|1|07:30'].coverage?.overall_fulfillment_rate).toBe(.75)
    covered.events['1|1|07:30'].coverage.overall_fulfillment_rate = 1
    expect(() => validateSchedulingDataset(covered)).toThrow()
  })

  it('rejects broken vehicle conservation', () => {
    const broken = dataset() as { events: Record<string, { lines: Array<{ vehicles: number; capacity: number }> }> }
    broken.events['1|1|07:30'].lines[0].vehicles = 9
    broken.events['1|1|07:30'].lines[0].capacity = 2160
    expect(() => validateSchedulingDataset(broken)).toThrow(/汇总不守恒/)
    const totals = dataset() as { events: Record<string, { total_demand: number }> }
    totals.events['1|1|07:30'].total_demand = 29
    expect(() => validateSchedulingDataset(totals)).toThrow(/汇总不守恒/)
  })

  it('maps the feasible vehicle range to 4–12 pixel widths', () => {
    expect(vehicleLineWeight(4)).toBe(4)
    expect(vehicleLineWeight(22)).toBe(12)
    expect(vehicleLineWeight(13)).toBe(8)
  })
})


it('使用实际车队参数校验，接受非默认配置', () => {
  const value = dataset() as { metadata: Record<string, number>; events: Record<string, { active_vehicles: number; idle_vehicles: number; vehicle_hours: number; exact_vehicle_hours: number; saved_vehicle_hours: number; saving_rate: number; lines: { vehicles: number; capacity: number }[]; short_gap_transition?: { from_allocation: number[]; to_allocation: number[] } }> }
  value.metadata.fleet_limit = 18
  value.metadata.min_vehicles_per_line = 2
  value.metadata.vehicle_capacity = 20
  for (const event of Object.values(value.events)) {
    Object.assign(event,{active_vehicles:18,idle_vehicles:0,vehicle_hours:9,exact_vehicle_hours:9,saved_vehicle_hours:0,saving_rate:0})
    for (const line of event.lines) { line.vehicles = 6; line.capacity = 1800 }
    if (event.short_gap_transition) {
      event.short_gap_transition.from_allocation = [6, 6, 6]
      event.short_gap_transition.to_allocation = [6, 6, 6]
    }
  }
  expect(validateSchedulingDataset(value).metadata.fleet_limit).toBe(18)
})


it('GA 与精确解比较使用既有浮点容差', () => {
  const value = dataset() as { events: Record<string, { ga_vehicle_hours_gap: number }> }
  value.events['1|1|07:30'].ga_vehicle_hours_gap = -1e-13
  expect(() => validateSchedulingDataset(value)).not.toThrow()
  value.events['1|1|07:30'].ga_vehicle_hours_gap = -1e-4
  expect(() => validateSchedulingDataset(value)).toThrow()
})

it('rejects old scheduling contracts', () => {
  for (const schema_version of [1, 2]) {
    expect(() => validateSchedulingDataset({ ...dataset() as object, schema_version })).toThrow()
  }
})

it('evaluates the evening gap jointly and records idle entry separately', () => {
  const value = validateSchedulingDataset(dataset())
  const first = value.events['1|1|18:20'], second = value.events['1|1|19:00']
  first.exact_vehicle_hours = 12.5
  second.exact_vehicle_hours = 11.5
  expect(() => validateSchedulingDataset(value)).not.toThrow()
  first.exact_vehicle_hours = 12
  Object.assign(second, {active_vehicles:25,idle_vehicles:5,vehicle_hours:12.5,exact_vehicle_hours:12.5,saved_vehicle_hours:2.5,saving_rate:1/6})
  second.lines[0].vehicles = 9
  second.lines[0].capacity = 2160
  second.short_gap_transition!.to_allocation = [9,8,8]
  second.short_gap_transition!.entered_vehicles = 1
  expect(() => validateSchedulingDataset(value)).not.toThrow()
  second.short_gap_transition!.entered_vehicles = 0
  expect(() => validateSchedulingDataset(value)).toThrow(/上线与退出/)
})
