import { beforeEach, describe, expect, it, vi } from 'vitest'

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
