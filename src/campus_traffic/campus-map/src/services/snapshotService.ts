interface Artifact { target: string; sha256: string; size?: number }
interface Snapshot { schema_version: number; source_run_id: string; artifacts: Artifact[] }
let snapshotPromise: Promise<Map<string, Artifact>> | undefined
const REQUIRED = ['locations.geojson', 'road-nodes.geojson', 'road-edges.geojson', 'xiaobai-stops.geojson', 'xiaobai-routes.geojson', 'v6-scheduling.json']

export async function activeSnapshot(): Promise<Map<string, Artifact>> {
  if (!snapshotPromise) snapshotPromise = (async () => {
    const run = new URLSearchParams(globalThis.location?.search).get('run')
    if (run !== null && !/^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$/.test(run)) throw new Error('运行编号无效')
    const url = run === null ? '/data/map-data-manifest.json' : `/data/snapshots/${run}/map-data-manifest.json`
    const response = await fetch(url, { cache: 'no-store' })
    if (!response.ok) throw new Error('地图快照清单加载失败')
    const document = await response.json() as Snapshot
    if (document.schema_version !== 1 || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$/.test(document.source_run_id) || !Array.isArray(document.artifacts)) throw new Error('地图快照清单结构非法')
    if (run !== null && document.source_run_id !== run) throw new Error('快照与所选运行不一致')
    const records = new Map<string, Artifact>()
    for (const record of document.artifacts) {
      if (typeof record.target !== 'string' || !/^[\w.-]+(\/[\w.-]+)+$/.test(record.target) || record.target.split('/').some(part => part === '.' || part === '..') || !/^[a-f0-9]{64}$/.test(record.sha256)) throw new Error('地图快照路径或哈希非法')
      const parts = record.target.split('/')
      const name = parts.at(-1)!
      if (parts.length !== 3 || parts[0] !== 'snapshots' || parts[1] !== document.source_run_id || records.has(name)) throw new Error('地图快照文件重复或来源混用')
      records.set(name, record)
    }
    if (REQUIRED.some(name => !records.has(name)) || Number(records.has('station-demand.json')) + Number(records.has('station-demand-statistics.json')) !== 1 || (document.schema_version === 1 && !records.has('snapshot.json'))) throw new Error('地图快照文件集合不完整')
    return records
  })()
  return snapshotPromise
}

export async function loadSnapshotJson<T>(fileName: string): Promise<T> {
  const snapshot = await activeSnapshot()
  const artifact = snapshot.get(fileName)
  if (!artifact) throw new Error(`当前快照未包含 ${fileName}`)
  const response = await fetch(`/data/${artifact.target}`, { cache: 'no-cache' })
  if (!response.ok) throw new Error(`加载 ${fileName} 失败（HTTP ${response.status}）`)
  const bytes = await response.arrayBuffer()
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
  if (hash !== artifact.sha256 || (artifact.size !== undefined && artifact.size !== bytes.byteLength)) throw new Error(`快照文件校验失败：${fileName}`)
  return JSON.parse(new TextDecoder().decode(bytes)) as T
}

export async function demandFileName(): Promise<string> {
  const snapshot = await activeSnapshot()
  return snapshot.has('station-demand.json') ? 'station-demand.json' : 'station-demand-statistics.json'
}
