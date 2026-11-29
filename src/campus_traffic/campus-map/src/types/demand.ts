export interface DemandSelection {
  week: number
  dayOfWeek: number
  eventTime: string
}

export interface StationDemandRecord {
  station_id: string
  station_name: string
  direct_expected?: number
  direct_predicted?: number
  uncovered_expected?: number
  uncovered_predicted?: number
  same_stop_excluded_expected?: number
  same_stop_excluded_predicted?: number
  effective_expected?: number
  effective_predicted?: number
  mean_demand: number
  p05_demand?: number
  p50_demand?: number
  p95_demand?: number
  simulation_count?: number
  expected_boarding_count?: number
  predicted_boarding_count?: number
}

export interface StationDemandMetadata {
  weeks: number[]
  weekdays: number[]
  event_times: string[]
  station_ids: string[]
  record_count: number
  event_count: number
  simulation_count?: number
  global_max_mean_demand: number
  global_max_expected_boarding_count?: number
  demand_basis?: 'deterministic'
  default_event: {
    week: number
    day_of_week: number
    demand_event_time: string
  }
}

export interface StationDemandDataset {
  schema_version: 1 | 2 | 3
  metadata: StationDemandMetadata
  events: Record<string, StationDemandRecord[]>
}

export interface DemandEventSummary {
  coverage?: Record<string, number>
  totalMeanDemand: number
  highestDemandStation: StationDemandRecord | null
  isZeroDemand: boolean
}
