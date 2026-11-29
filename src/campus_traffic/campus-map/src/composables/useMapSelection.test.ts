import { describe, expect, it } from 'vitest'
import { useMapSelection } from './useMapSelection'

describe('共享时间选择', () => {
  it('使用首份数据默认事件，后加载的数据不重置用户选择', () => {
    const selection = useMapSelection()
    selection.initialize(2, 3, '18:20')
    selection.week.value = 4
    selection.initialize(1, 1, '07:30')
    expect(selection.week.value).toBe(4)
    expect(selection.day.value).toBe(3)
    expect(selection.eventTime.value).toBe('18:20')
  })
  it('需求与调度通过窗口映射双向联动', () => {
    const selection = useMapSelection()
    selection.eventTime.value = '19:00'
    expect(selection.windowStart.value).toBe('19:00')
    selection.windowStart.value = '21:10'
    expect(selection.eventTime.value).toBe('21:10')
    expect(() => { selection.eventTime.value = 'invalid' }).toThrow()
  })
})
