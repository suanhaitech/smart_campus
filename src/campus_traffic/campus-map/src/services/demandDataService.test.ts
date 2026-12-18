import { describe, expect, it } from 'vitest'
import {
  createDemandEventKey,
  getDemandByEvent,
  getDemandRadius,
  getEventSummary,
  validateDemandDataset,
  weekdayLabel,
} from './demandDataService'
import type { StationDemandDataset, StationDemandRecord } from '../types/demand'

const zeroRecords: StationDemandRecord[] = Array.from({ length: 13 }, (_, index) => ({
  station_id: `S${String(index + 1).padStart(2, '0')}`,
  station_name: `站点${index + 1}`,
  mean_demand: 0,
  p05_demand: 0,
  p50_demand: 0,
  p95_demand: 0,
  simulation_count: 100,
}))

const dataset = {
  events: {
    '1|2|18:20': zeroRecords,
  },
} as unknown as StationDemandDataset

describe('demandDataService', () => {
  it('uses a stable event key and O(1) event lookup', () => {
    expect(createDemandEventKey(1, 2, '18:20')).toBe('1|2|18:20')
    expect(getDemandByEvent(dataset, 1, 2, '18:20')).toBe(zeroRecords)
    expect(getDemandByEvent(dataset, 1, 2, '19:00')).toBeUndefined()
  })

  it('keeps a valid all-zero event distinct from missing data', () => {
    const records = getDemandByEvent(dataset, 1, 2, '18:20')
    expect(records).toHaveLength(13)
    expect(getEventSummary(records ?? []).isZeroDemand).toBe(true)
    expect(getEventSummary(records ?? []).highestDemandStation).toBeNull()
  })

  it('applies global square-root radius scaling with fixed bounds', () => {
    expect(getDemandRadius(0, 100)).toBe(7)
    expect(getDemandRadius(25, 100)).toBeCloseTo(16.5)
    expect(getDemandRadius(100, 100)).toBe(26)
    expect(getDemandRadius(200, 100)).toBe(26)
  })

  it('summarizes total demand and the highest station without rounding data', () => {
    const records: StationDemandRecord[] = [
      { ...zeroRecords[0], mean_demand: 12.25 },
      { ...zeroRecords[1], mean_demand: 7.5 },
    ]

    const summary = getEventSummary(records)

    expect(summary.totalMeanDemand).toBeCloseTo(19.75)
    expect(summary.highestDemandStation?.station_id).toBe('S01')
    expect(summary.isZeroDemand).toBe(false)
  })

  it('formats supported weekdays for the control panel', () => {
    expect(weekdayLabel(1)).toBe('星期一')
    expect(weekdayLabel(5)).toBe('星期五')
  })

  it('accepts deterministic v2 records without simulation quantiles', () => {
    const weeks = Array.from({ length: 18 }, (_, index) => index + 1)
    const weekdays = [1, 2, 3, 4, 5]
    const eventTimes = ['07:30', '09:40', '11:50', '12:20', '12:50', '14:00', '16:10', '18:20', '19:00', '19:30', '21:10']
    const events = Object.fromEntries(weeks.flatMap((week) => weekdays.flatMap((day) =>
      eventTimes.map((time) => [createDemandEventKey(week, day, time), [{
        station_id: 'S01', station_name: '站点1', expected_boarding_count: 1.25,
        predicted_boarding_count: 1,
      }]]),
    )))
    const value = {
      schema_version: 2,
      metadata: { demand_basis: 'deterministic', weeks, weekdays, event_times: eventTimes,
        station_ids: ['S01'], record_count: 990, event_count: 990,
        global_max_expected_boarding_count: 1.25,
        default_event: { week: 1, day_of_week: 1, demand_event_time: '07:30' } },
      events,
    }
    const validated = validateDemandDataset(value)
    const record = validated.events['1|1|07:30'][0]
    expect(record.mean_demand).toBe(1.25)
    expect(record.p05_demand).toBeUndefined()
    expect(record.predicted_boarding_count).toBe(1)
    const serviceTimes = eventTimes.filter((time) => !['12:20', '12:50', '19:30'].includes(time))
    const serviceEvents = Object.fromEntries(Object.entries(events).filter(([key]) =>
      serviceTimes.includes(key.split('|')[2])))
    const current = { ...value, metadata: { ...value.metadata, event_times: serviceTimes,
      record_count: 720, event_count: 720 }, events: serviceEvents }
    expect(Object.keys(validateDemandDataset(current).events)).toHaveLength(720)
    const fallTimes = [...serviceTimes, '22:05']
    const fall = { metadata: { ...current.metadata, weeks: weeks.slice(1), event_times: fallTimes,
      event_count: 765, record_count: 765, default_event: { ...value.metadata.default_event, week: 2 } },
      schema_version: 2, events: Object.fromEntries(weeks.slice(1).flatMap(w => weekdays.flatMap(d =>
        fallTimes.map(t => [createDemandEventKey(w, d, t), events['1|1|07:30']])))) }
    expect(Object.keys(validateDemandDataset(fall).events)).toHaveLength(765)
    expect(() => validateDemandDataset({ ...fall, metadata: { ...fall.metadata, weeks } })).toThrow()
    const covered = { ...value, schema_version: 3,
      metadata: { ...value.metadata, global_max_expected_boarding_count: .75 },
      events: Object.fromEntries(Object.entries(events).map(([key, records]) => [key, records.map((row) => ({
        ...row, direct_expected: .5, uncovered_expected: .25, same_stop_excluded_expected: .5,
        direct_predicted: 0, uncovered_predicted: 1, same_stop_excluded_predicted: 0,
        effective_expected: .75, effective_predicted: 1,
      }))])),
    }
    const effective = validateDemandDataset(covered).events['1|1|07:30']
    expect(effective[0].mean_demand).toBe(.75)
    expect(getEventSummary(effective).coverage?.uncovered_predicted).toBe(1)
    covered.events['1|1|07:30'][0].effective_expected = 1.25
    expect(() => validateDemandDataset(covered)).toThrow()

  })
})
