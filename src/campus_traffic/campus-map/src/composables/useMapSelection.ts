import { computed, ref } from 'vue'
import { WINDOW_EVENT_TIMES } from '../services/displayContracts'

export function useMapSelection() {
  const week = ref(1), day = ref(1), windowStart = ref('')
  const eventTime = computed({
    get: () => WINDOW_EVENT_TIMES.get(windowStart.value) ?? '',
    set: (time: string) => {
      const match = [...WINDOW_EVENT_TIMES].find(([, event]) => event === time)
      if (!match) throw new Error('需求时刻没有对应的服务窗口')
      windowStart.value = match[0]
    },
  })
  function initialize(w: number, d: number, time: string) {
    if (windowStart.value) return
    week.value = w; day.value = d; eventTime.value = time
  }
  return { week, day, windowStart, eventTime, initialize }
}
