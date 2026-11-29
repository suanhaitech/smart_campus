<script setup lang="ts">
import type { DemandEventSummary } from '../types/demand'
import { weekdayLabel } from '../services/demandDataService'

const props = defineProps<{
  isLoading: boolean
  errorMessage: string
  dataMissing: boolean
  weeks: number[]
  weekdays: number[]
  eventTimes: string[]
  selectedWeek: number
  selectedDayOfWeek: number
  selectedEventTime: string
  summary: DemandEventSummary | null
  deterministic: boolean
}>()

const emit = defineEmits<{
  'update:selectedWeek': [value: number]
  'update:selectedDayOfWeek': [value: number]
  'update:selectedEventTime': [value: string]
}>()

function numberFromSelect(event: Event): number {
  return Number((event.target as HTMLSelectElement).value)
}

function stringFromSelect(event: Event): string {
  return (event.target as HTMLSelectElement).value
}
</script>

<template>
  <aside class="demand-panel" aria-labelledby="demand-panel-title">
    <div class="demand-panel__heading">
      <span>STATION DEMAND</span>
      <h2 id="demand-panel-title">课程与就餐出行需求</h2>
    </div>

    <div class="demand-panel__controls">
      <label>
        <span>教学周</span>
        <select
          :value="props.selectedWeek"
          :disabled="props.isLoading || Boolean(props.errorMessage)"
          @change="emit('update:selectedWeek', numberFromSelect($event))"
        >
          <option v-for="week in props.weeks" :key="week" :value="week">第{{ week }}周</option>
        </select>
      </label>
      <label>
        <span>星期</span>
        <select
          :value="props.selectedDayOfWeek"
          :disabled="props.isLoading || Boolean(props.errorMessage)"
          @change="emit('update:selectedDayOfWeek', numberFromSelect($event))"
        >
          <option v-for="day in props.weekdays" :key="day" :value="day">
            {{ weekdayLabel(day) }}
          </option>
        </select>
      </label>
      <label>
        <span>需求事件时刻</span>
        <select
          :value="props.selectedEventTime"
          :disabled="props.isLoading || Boolean(props.errorMessage)"
          @change="emit('update:selectedEventTime', stringFromSelect($event))"
        >
          <option v-for="eventTime in props.eventTimes" :key="eventTime" :value="eventTime">
            {{ eventTime }}
          </option>
        </select>
      </label>
    </div>

    <p v-if="props.isLoading" class="demand-panel__status" role="status">需求数据加载中</p>
    <p v-else-if="props.errorMessage" class="demand-panel__status demand-panel__status--error" role="alert">
      {{ props.errorMessage }}
    </p>
    <p v-else-if="props.dataMissing" class="demand-panel__status" role="status">
      当前条件暂无需求数据
    </p>
    <div v-else-if="props.summary" class="demand-panel__summary" aria-live="polite">
      <p class="demand-panel__event">
        第{{ props.selectedWeek }}周 · {{ weekdayLabel(props.selectedDayOfWeek) }} ·
        {{ props.selectedEventTime }}
      </p>
      <p v-if="props.summary.isZeroDemand" class="demand-panel__zero">
        {{ props.summary.coverage ? '无有效需求' : '当前事件预测乘车需求为0' }}
      </p>
      <dl v-else>
        <div>
          <dt>{{ props.deterministic ? (props.summary.coverage ? '有效期望乘车人数' : '总期望乘车人数') : '总平均需求' }}</dt>
          <dd>{{ Math.round(props.summary.totalMeanDemand).toLocaleString('zh-CN') }} 人</dd>
        </div>
        <div>
          <dt>最高需求站点</dt>
          <dd>{{ props.summary.highestDemandStation?.station_name ?? '—' }}</dd>
        </div>
      </dl>
      <dl v-if="props.summary.coverage">
        <div><dt>有效预测人数</dt><dd>{{ props.summary.coverage.effective_predicted }} 人</dd></div>
        <div><dt>潜在预测人数</dt><dd>{{ props.summary.coverage.predicted_boarding_count }} 人</dd></div>
        <div><dt>直达预测人数</dt><dd>{{ props.summary.coverage.direct_predicted }} 人</dd></div>
        <div><dt>未覆盖预测人数</dt><dd>{{ props.summary.coverage.uncovered_predicted }} 人</dd></div>
        <div><dt>同站排除人数</dt><dd>{{ props.summary.coverage.same_stop_excluded_predicted }} 人</dd></div>
      </dl>
      <p v-else>历史版本未提供覆盖指标</p>
    </div>
  </aside>
</template>

<style scoped>
.demand-panel {
  position: absolute;
  z-index: 850;
  top: 9.2rem;
  left: 1.25rem;
  width: 19rem;
  max-height: calc(100% - 10.2rem);
  overflow: auto;
  padding: 0.78rem 0.9rem 0.82rem;
  border: 1px solid var(--panel-border);
  border-radius: 9px;
  background: var(--panel-background);
  box-shadow: var(--panel-shadow);
  color: var(--text-color);
}

.demand-panel__heading {
  margin-bottom: 0.65rem;
  border-bottom: 1px solid var(--soft-divider);
  padding-bottom: 0.48rem;
}

.demand-panel__heading span {
  display: block;
  margin-bottom: 0.18rem;
  color: var(--teaching-deep);
  font-size: 0.55rem;
  font-weight: 800;
  letter-spacing: 0.14em;
}

.demand-panel__heading h2 {
  margin: 0;
  font-size: 0.9rem;
}

.demand-panel__controls {
  display: grid;
  grid-template-columns: 0.82fr 0.95fr 1.23fr;
  gap: 0.48rem;
}

.demand-panel__controls label {
  display: grid;
  gap: 0.22rem;
  min-width: 0;
}

.demand-panel__controls label > span {
  color: var(--muted-text);
  font-size: 0.62rem;
  font-weight: 700;
}

.demand-panel__controls select {
  width: 100%;
  min-width: 0;
  height: 1.9rem;
  border: 1px solid var(--panel-border);
  border-radius: 5px;
  background: var(--panel-background-solid);
  color: var(--text-color);
  font-size: 0.68rem;
}

.demand-panel__controls select:focus-visible {
  outline: 2px solid var(--teaching-color);
  outline-offset: 1px;
}

.demand-panel__status,
.demand-panel__zero {
  margin: 0.65rem 0 0;
  color: var(--muted-text);
  font-size: 0.7rem;
  line-height: 1.45;
}

.demand-panel__status--error {
  color: var(--error-color);
}

.demand-panel__event {
  margin: 0.68rem 0 0.48rem;
  color: var(--teaching-deep);
  font-size: 0.69rem;
  font-weight: 750;
}

.demand-panel__summary dl {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.35rem 0.7rem;
  margin: 0;
}

.demand-panel__summary dl > div {
  min-width: 0;
}

.demand-panel__summary dt {
  color: var(--muted-text);
  font-size: 0.58rem;
}

.demand-panel__summary dd {
  overflow: hidden;
  margin: 0.12rem 0 0;
  color: var(--text-color);
  font-size: 0.76rem;
  font-weight: 750;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 640px) {
  .demand-panel {
    top: 8.4rem;
    right: 0.65rem;
    left: 0.65rem;
    width: auto;
    padding: 0.65rem 0.72rem 0.7rem;
  }

  .demand-panel__heading {
    margin-bottom: 0.5rem;
    padding-bottom: 0.4rem;
  }

  .demand-panel__controls {
    gap: 0.35rem;
  }
}
</style>
