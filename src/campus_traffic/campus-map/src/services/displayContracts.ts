// 与 Python 基础契约通过测试核对，不生成第二套业务规则。
export const SERVICE_WINDOWS = ['07:30|08:00', '09:40|10:10', '11:50|12:20', '14:00|14:30', '16:10|16:40', '18:20|18:50', '19:00|19:30', '21:10|21:40']
export const LEGACY_WINDOWS = ['07:30|08:00', '09:40|10:10', '11:50|12:20', '12:20|12:50', '12:50|13:20', '14:00|14:30', '16:10|16:40', '18:20|18:50', '19:00|19:30', '19:30|20:00', '21:10|21:40']
export const SERVICE_EVENT_TIMES = SERVICE_WINDOWS.map(window => window.split('|')[0])
export const LEGACY_EVENT_TIMES = LEGACY_WINDOWS.map(window => window.split('|')[0])
export const WINDOW_EVENT_TIMES = new Map([...SERVICE_WINDOWS, ...LEGACY_WINDOWS].map(window => {
  const [start] = window.split('|')
  return [start, start]
}))
