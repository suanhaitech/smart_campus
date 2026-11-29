export type XiaobaiLineId = 1 | 2 | 3

export interface SchedulingWindow {
  start: string
  end: string
}

export interface V6LineSchedule {
  line_id: XiaobaiLineId
  route_length_m: number
  demand: number
  vehicles: number
  capacity: number
  served_demand: number
  unmet_demand: number
  baseline_unmet_demand: number
  fulfillment_rate: number
}

export interface V6ShortGapTransition {
  from_window_start: '18:20'
  from_window_end: '18:50'
  to_window_start: '19:00'
  to_window_end: '19:30'
  gap_start: '18:50'
  gap_end: '19:00'
  gap_duration_minutes: 10
  from_allocation: [number, number, number]
  to_allocation: [number, number, number]
  entered_vehicles: number
  exited_vehicles: number
  reassigned_vehicles: number
  max_reassigned_vehicles: number
  constraint_valid: boolean
  constraint_binding: boolean
}

export interface V6ScheduleEvent {
  week: number
  day_of_week: number
  window_start: string
  window_end: string
  coverage?: {
    direct_demand: number; uncovered_demand: number; effective_demand: number
    direct_coverage_rate: number; direct_fulfillment_rate: number
    overall_fulfillment_rate: number; overall_unmet_demand: number
    same_stop_excluded: number; no_effective_demand: boolean
  }
  total_demand: number
  active_vehicles: number
  idle_vehicles: number
  vehicle_hours: number
  exact_vehicle_hours: number
  saved_vehicle_hours: number
  saving_rate: number
  optimization_scope: 'window' | 'short_gap_pair'
  ga_vehicle_hours_gap: number
  is_ga_optimal: boolean
  lines: V6LineSchedule[]
  short_gap_transition?: V6ShortGapTransition
}

export interface V6SchedulingDataset {
  schema_version: 3
  metadata: {
    model_version: 'v6'
    solution_type: 'ga'
    weeks: number[]
    weekdays: number[]
    windows: SchedulingWindow[]
    line_ids: XiaobaiLineId[]
    event_count: number
    line_record_count: number
    transition_count: number
    fleet_limit: number
    min_vehicles_per_line: number
    vehicle_capacity: number
    average_speed_kmh: number
    window_duration_hours: number
    default_event: {
      week: number
      day_of_week: number
      window_start: string
    }
  }
  events: Record<string, V6ScheduleEvent>
}
