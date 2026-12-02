import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LEGACY_EVENT_TIMES } from './displayContracts'

const encoder = new TextEncoder()
async function hash(value: string) {
  const digest = await crypto.subtle.digest('SHA-256', encoder.encode(value))
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('')
}
async function fixture() {
  const content = JSON.stringify({ type: 'FeatureCollection', features: [] })
  const digest = await hash(content)
  const names = ['locations.geojson', 'road-nodes.geojson', 'road-edges.geojson', 'xiaobai-stops.geojson', 'xiaobai-routes.geojson', 'station-demand.json', 'v6-scheduling.json', 'snapshot.json']
  return { content, manifest: { schema_version: 1, source_run_id: 'run-1', artifacts: names.map(name => ({ target: `snapshots/run-1/${name}`, sha256: digest, size: encoder.encode(content).length })) } }
}

beforeEach(() => { vi.resetModules(); vi.unstubAllGlobals() })
describe('固定快照加载', () => {
  it('页面内只读一次指针，并校验内容哈希', async () => {
    const { content, manifest } = await fixture()
    const fetcher = vi.fn(async (url: string) => new Response(url.includes('map-data-manifest') ? JSON.stringify(manifest) : content))
    vi.stubGlobal('fetch', fetcher)
    const { loadSnapshotJson } = await import('./snapshotService')
    await Promise.all([loadSnapshotJson('locations.geojson'), loadSnapshotJson('road-nodes.geojson')])
    expect(fetcher.mock.calls.filter(([url]) => url.includes('map-data-manifest'))).toHaveLength(1)
    expect(fetcher.mock.calls.every(([url]) => url.includes('map-data-manifest') || url.includes('/snapshots/run-1/'))).toBe(true)
  })
  it('读取旧版 Monte Carlo 文件并保留均值和分位数', async () => {
    const { content, manifest } = await fixture()
    const weeks = Array.from({ length: 18 }, (_, index) => index + 1)
    const weekdays = [1, 2, 3, 4, 5]
    const record = { station_id: 'S01', station_name: '站点1', mean_demand: 12.5,
      p05_demand: 5, p50_demand: 12, p95_demand: 24, simulation_count: 100 }
    const events = Object.fromEntries(weeks.flatMap(week => weekdays.flatMap(day =>
      LEGACY_EVENT_TIMES.map(time => [`${week}|${day}|${time}`, [record]]),
    )))
    const demand = JSON.stringify({ schema_version: 1, events, metadata: {
      weeks, weekdays, event_times: LEGACY_EVENT_TIMES, station_ids: ['S01'], event_count: 990,
      record_count: 990, simulation_count: 100, global_max_mean_demand: record.mean_demand,
      default_event: { week: 1, day_of_week: 1, demand_event_time: '07:30' },
    } })
    const legacyPath = 'snapshots/run-1/station-demand-statistics.json'
    const index = manifest.artifacts.findIndex(({ target }) => target.endsWith('/station-demand.json'))
    manifest.artifacts[index] = { target: legacyPath, sha256: await hash(demand), size: encoder.encode(demand).length }
    vi.stubGlobal('location', { search: '?run=run-1' })
    const fetcher = vi.fn(async (url: string) => {
      if (url.endsWith('/map-data-manifest.json')) return new Response(JSON.stringify(manifest))
      if (url.endsWith(legacyPath)) return new Response(demand)
      return new Response(content)
    })
    vi.stubGlobal('fetch', fetcher)
    const { loadDemandData } = await import('./demandDataService')
    const dataset = await loadDemandData()
    expect(dataset.schema_version).toBe(1)
    expect(dataset.events['1|1|07:30']).toEqual([record])
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      '/data/snapshots/run-1/map-data-manifest.json', `/data/${legacyPath}`,
    ])
  })
  it.each(['missing', 'mixed', 'duplicate', 'traversal'])('拒绝 %s 清单', async (kind) => {
    const { manifest } = await fixture()
    if (kind === 'missing') manifest.artifacts.pop()
    if (kind === 'mixed') manifest.artifacts[0].target = 'snapshots/other/locations.geojson'
    if (kind === 'duplicate') manifest.artifacts.push(manifest.artifacts[0])
    if (kind === 'traversal') manifest.artifacts[0].target = 'snapshots/../locations.geojson'
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(manifest))))
    const { activeSnapshot } = await import('./snapshotService')
    await expect(activeSnapshot()).rejects.toThrow()
  })
  it('哈希损坏时不回退散落文件', async () => {
    const { manifest } = await fixture()
    const fetcher = vi.fn(async (url: string) => new Response(url.includes('map-data-manifest') ? JSON.stringify(manifest) : '{}'))
    vi.stubGlobal('fetch', fetcher)
    const { loadSnapshotJson } = await import('./snapshotService')
    await expect(loadSnapshotJson('locations.geojson')).rejects.toThrow('校验失败')
    expect(fetcher).toHaveBeenCalledTimes(2)
  })
  it('清单缺失时明确报错', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 404 })))
    const { activeSnapshot } = await import('./snapshotService')
    await expect(activeSnapshot()).rejects.toThrow('清单加载失败')
  })
})
