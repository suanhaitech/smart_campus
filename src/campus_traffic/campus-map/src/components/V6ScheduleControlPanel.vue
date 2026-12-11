<script setup lang="ts">
import { weekdayLabel } from '../services/demandDataService'
import type { SchedulingWindow, V6ScheduleEvent } from '../types/scheduling'

defineProps<{
  isLoading: boolean
  errorMessage: string
  weeks: number[]
  weekdays: number[]
  windows: SchedulingWindow[]
  lineIds: number[]
  selectedWeek: number
  selectedDayOfWeek: number
  selectedWindowStart: string
  selectedLine: 'all' | '1' | '2' | '3'
  event: V6ScheduleEvent | null
}>()

const emit = defineEmits<{
  'update:selectedWeek': [value: number]
  'update:selectedDayOfWeek': [value: number]
  'update:selectedWindowStart': [value: string]
  'update:selectedLine': [value: 'all' | '1' | '2' | '3']
}>()

function numberValue(event: Event): number {
  return Number((event.target as HTMLSelectElement).value)
}

function stringValue(event: Event): string {
  return (event.target as HTMLSelectElement).value
}

function lineValue(event: Event): 'all' | '1' | '2' | '3' {
  return (event.target as HTMLSelectElement).value as 'all' | '1' | '2' | '3'
}
</script>

<template>
  <aside class="schedule-panel" aria-labelledby="schedule-panel-title">
    <div class="schedule-panel__heading">
      <span>V6 GA SCHEDULING</span>
      <h2 id="schedule-panel-title">分时车辆调度</h2>
    </div>

    <div class="schedule-panel__controls">
      <label>
        <span>教学周</span>
        <select :value="selectedWeek" :disabled="isLoading || Boolean(errorMessage)" @change="emit('update:selectedWeek', numberValue($event))">
          <option v-for="week in weeks" :key="week" :value="week">第{{ week }}周</option>
        </select>
      </label>
      <label>
        <span>星期</span>
        <select :value="selectedDayOfWeek" :disabled="isLoading || Boolean(errorMessage)" @change="emit('update:selectedDayOfWeek', numberValue($event))">
          <option v-for="day in weekdays" :key="day" :value="day">{{ weekdayLabel(day) }}</option>
        </select>
      </label>
      <label>
        <span>服务窗口</span>
        <select :value="selectedWindowStart" :disabled="isLoading || Boolean(errorMessage)" @change="emit('update:selectedWindowStart', stringValue($event))">
          <option v-for="window in windows" :key="window.start" :value="window.start">
            {{ window.start }}–{{ window.end }}
          </option>
        </select>
      </label>
      <label>
        <span>线路筛选</span>
        <select :value="selectedLine" :disabled="isLoading || Boolean(errorMessage)" @change="emit('update:selectedLine', lineValue($event))">
          <option value="all">全部线路</option>
          <option v-for="id in lineIds" :key="id" :value="String(id)">{{ id }}号线</option>
        </select>
      </label>
    </div>

    <p v-if="isLoading" class="schedule-panel__status">调度数据加载中</p>
    <p v-else-if="errorMessage" class="schedule-panel__status schedule-panel__status--error" role="alert">
      {{ errorMessage }}
    </p>
    <template v-else-if="event">
      <section class="short-gap-card">
        <p>全部线路投入 {{ event.active_vehicles }} 辆 · 待命 {{ event.idle_vehicles }} 辆</p>
        <p>运营 {{ event.vehicle_hours.toFixed(1) }} 车时 · 节省 {{ event.saved_vehicle_hours.toFixed(1) }} 车时（{{ (event.saving_rate*100).toFixed(1) }}%）</p>
        <p>{{ event.optimization_scope === 'short_gap_pair' ? '晚间两窗口合计' : '当前窗口' }}：距精确最少投入 {{ event.ga_vehicle_hours_gap.toFixed(1) }} 车时</p>
      </section>
      <section v-if="event.coverage" class="short-gap-card">
        <p v-if="event.coverage.no_effective_demand">无有效需求</p>
        <template v-else>
          <p v-if="event.coverage.direct_demand === 0">无直达需求</p>
          <p>未覆盖需求：{{ event.coverage.uncovered_demand.toFixed(0) }} 人</p>
          <p>同站排除：{{ event.coverage.same_stop_excluded }} 人</p>
          <p>直达覆盖率：{{ (event.coverage.direct_coverage_rate * 100).toFixed(1) }}%</p>
          <p>直达需求满足率：{{ (event.coverage.direct_fulfillment_rate * 100).toFixed(1) }}%</p>
          <p>总体需求满足率：{{ (event.coverage.overall_fulfillment_rate * 100).toFixed(1) }}%</p>
          <p>总体缺口：{{ event.coverage.overall_unmet_demand.toFixed(1) }} 人</p>
        </template>
      </section>
      <p v-else>当前采用站点均分，仅评价线路需求满足率</p>
      <p class="schedule-panel__event">
        第{{ selectedWeek }}周 · {{ weekdayLabel(selectedDayOfWeek) }} ·
        {{ event.window_start }}–{{ event.window_end }}
      </p>
      <p v-if="event.total_demand === 0" class="schedule-panel__status">
        该窗口无线路需求，仍按每条线路最低车辆数保留配置。
      </p>
      <div class="schedule-panel__lines">
        <article
          v-for="line in event.lines.filter(line => selectedLine === 'all' || String(line.line_id) === selectedLine)"
          :key="line.line_id"
          class="schedule-line"
          :class="`schedule-line--${line.line_id}`"
        >
          <header><strong>{{ line.line_id }}号线</strong><b>{{ line.vehicles }}辆</b></header>
          <dl>
            <div><dt>需求</dt><dd>{{ line.demand.toFixed(1) }}</dd></div>
            <div><dt>能力</dt><dd>{{ line.capacity.toFixed(1) }}</dd></div>
            <div><dt>缺口</dt><dd :class="{ 'is-shortage': line.unmet_demand > 1e-8 }">{{ line.unmet_demand.toFixed(1) }}</dd></div>
            <div><dt>{{ event.coverage ? '直达需求满足率' : '满足率' }}</dt><dd>{{ (line.fulfillment_rate * 100).toFixed(1) }}%</dd></div>
          </dl>
        </article>
      </div>
      <section v-if="event.short_gap_transition" class="short-gap-card">
        <strong>18:50–19:00短间隔约束</strong>
        <p>
          {{ event.short_gap_transition.from_window_start }}
          [{{ event.short_gap_transition.from_allocation.join(', ') }}]
          → {{ event.short_gap_transition.to_window_start }}
          [{{ event.short_gap_transition.to_allocation.join(', ') }}]
        </p>
        <p>上线 {{ event.short_gap_transition.entered_vehicles }} 辆 · 退出 {{ event.short_gap_transition.exited_vehicles }} 辆（不占换线额度）</p>
        <span>
          换线{{ event.short_gap_transition.reassigned_vehicles }}辆 / 最多{{ event.short_gap_transition.max_reassigned_vehicles }}辆
          · {{ event.short_gap_transition.constraint_binding ? '约束取等号' : '约束未取等号' }}
        </span>
      </section>
    </template>
  </aside>
</template>

<style scoped>
.schedule-panel {
  position: absolute;
  z-index: 850;
  top: 9.2rem;
  left: 1.25rem;
  width: 22rem;
  max-height: calc(100% - 10.2rem);
  overflow: auto;
  padding: 0.78rem 0.9rem 0.82rem;
  border: 1px solid var(--panel-border);
  border-radius: 9px;
  background: var(--panel-background);
  box-shadow: var(--panel-shadow);
  color: var(--text-color);
}

.schedule-panel__heading {
  margin-bottom: 0.65rem;
  border-bottom: 1px solid var(--soft-divider);
  padding-bottom: 0.48rem;
}

.schedule-panel__heading span {
  display: block;
  color: var(--teaching-deep);
  font-size: 0.55rem;
  font-weight: 800;
  letter-spacing: 0.14em;
}

.schedule-panel__heading h2 { margin: 0.18rem 0 0; font-size: 0.9rem; }
.schedule-panel__controls { display: grid; grid-template-columns: 0.8fr 0.9fr 1.35fr 1fr; gap: 0.42rem; }
.schedule-panel__controls label { display: grid; gap: 0.22rem; min-width: 0; }
.schedule-panel__controls span { color: var(--muted-text); font-size: 0.59rem; font-weight: 700; }
.schedule-panel__controls select { width: 100%; min-width: 0; height: 1.9rem; border: 1px solid var(--panel-border); border-radius: 5px; background: var(--panel-background-solid); color: var(--text-color); font-size: 0.65rem; }
.schedule-panel__status { margin: 0.65rem 0 0; color: var(--muted-text); font-size: 0.7rem; }
.schedule-panel__status--error { color: var(--error-color); }
.schedule-panel__event { margin: 0.7rem 0 0.48rem; color: var(--teaching-deep); font-size: 0.69rem; font-weight: 750; }
.schedule-panel__lines { display: grid; gap: 0.4rem; }
.schedule-line { border: 1px solid var(--soft-divider); border-left: 4px solid; border-radius: 6px; padding: 0.42rem 0.5rem; background: rgba(255, 255, 255, 0.55); }
.schedule-line--1 { border-left-color: var(--route-line-1); }
.schedule-line--2 { border-left-color: var(--route-line-2); }
.schedule-line--3 { border-left-color: var(--route-line-3); }
.schedule-line header { display: flex; justify-content: space-between; font-size: 0.72rem; }
.schedule-line dl { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.3rem; margin: 0.35rem 0 0; }
.schedule-line dl div { min-width: 0; }
.schedule-line dt { color: var(--muted-text); font-size: 0.55rem; }
.schedule-line dd { margin: 0.08rem 0 0; font-size: 0.66rem; font-weight: 750; }
.schedule-line dd.is-shortage { color: var(--error-color); }
.short-gap-card { margin-top: 0.55rem; border: 1px solid var(--warning-border); border-radius: 6px; padding: 0.48rem 0.55rem; background: var(--warning-background); font-size: 0.65rem; }
.short-gap-card p { margin: 0.28rem 0; font-weight: 750; }
.short-gap-card span { color: var(--warning-color); }

@media (max-width: 640px) {
  .schedule-panel { top: 8.4rem; right: 0.65rem; left: 0.65rem; width: auto; max-height: calc(100% - 9rem); }
  .schedule-panel__controls { grid-template-columns: 1fr 1fr; }
}
</style>
