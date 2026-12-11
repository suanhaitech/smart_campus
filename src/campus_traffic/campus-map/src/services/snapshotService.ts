import { sha256 } from 'js-sha256'

interface Artifact { url: string; sha256: string; size?: number }
interface PublishedSnapshot {
  schema_version: number
  source_run_id: string
  artifacts: { target: string; sha256: string; size?: number }[]
}
type MapSource = { kind: 'snapshot'; records: Map<string, Artifact> } | { kind: 'image'; url: string }
let sourcePromise: Promise<MapSource> | undefined
const REQUIRED = ['locations.geojson', 'road-nodes.geojson', 'road-edges.geojson', 'xiaobai-stops.geojson', 'xiaobai-routes.geojson', 'v6-scheduling.json']
const TASK_FILES = new Set([...REQUIRED, 'station-demand.json'])

async function readMapSource(): Promise<MapSource> {
  const params = new URLSearchParams(globalThis.location?.search)
  const taskRoot = params.get('taskRoot')
  if (taskRoot === null) return publishedSource(params.get('run'))
  if (!taskRoot || params.has('run')) throw new Error('任务目录参数无效')
  const base = new URL(taskRoot, location.origin)
  if (base.origin !== location.origin || base.search || base.hash || base.pathname.startsWith('//')) throw new Error('任务目录应为同源文件路径')
  const root = base.pathname.replace(/\/?$/, '/')
  const options: RequestInit = { cache: 'no-store', headers: { Accept: 'application/json' } }
  const marker = await fetch(root + 'description.json', options)
  if (!marker.ok && marker.status !== 404) throw new Error('任务标识加载失败')
  if (marker.ok && (await marker.json()).type !== 'campus-map') throw new Error('任务标识不是校园地图')
  const response = await fetch(root + 'snapshot.json', options)
  if (response.status === 404) return { kind: 'image', url: root + 'campus-map.png' }
  if (!marker.ok) throw new Error('任务缺少 description.json')
  if (!response.ok) throw new Error('任务快照清单加载失败')
  const document = await response.json()
  if (document.schema_version !== 1 || !Array.isArray(document.artifacts)) throw new Error('任务快照清单结构非法')
  const records = new Map<string, Artifact>()
  for (const item of document.artifacts) {
    if (!TASK_FILES.has(item.path) || records.has(item.path) || !/^[a-f0-9]{64}$/.test(item.sha256)
      || !Number.isSafeInteger(item.size) || item.size < 0) throw new Error('任务快照文件记录无效')
    records.set(item.path, { url: root + item.path, sha256: item.sha256, size: item.size })
  }
  if (records.size !== TASK_FILES.size) throw new Error('任务快照文件集合不完整')
  return { kind: 'snapshot', records }
}

async function publishedSource(run: string | null): Promise<MapSource> {
  if (run !== null && !/^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$/.test(run)) throw new Error('运行编号无效')
  const url = run === null ? '/data/map-data-manifest.json' : `/data/snapshots/${run}/map-data-manifest.json`
  const response = await fetch(url, { cache: 'no-store' })
  if (!response.ok) throw new Error('地图快照清单加载失败')
  const document = await response.json() as PublishedSnapshot
  if (document.schema_version !== 1 || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,100}$/.test(document.source_run_id) || !Array.isArray(document.artifacts)) throw new Error('地图快照清单结构非法')
  if (run !== null && document.source_run_id !== run) throw new Error('快照与所选运行不一致')
  const records = new Map<string, Artifact>()
  for (const record of document.artifacts) {
    if (typeof record.target !== 'string' || !/^[\w.-]+(\/[\w.-]+)+$/.test(record.target) || record.target.split('/').some(part => part === '.' || part === '..') || !/^[a-f0-9]{64}$/.test(record.sha256)) throw new Error('地图快照路径或哈希非法')
    const parts = record.target.split('/')
    const name = parts.at(-1)!
    if (parts.length !== 3 || parts[0] !== 'snapshots' || parts[1] !== document.source_run_id || records.has(name)) throw new Error('地图快照文件重复或来源混用')
    records.set(name, { url: '/data/' + record.target, size: record.size, sha256: record.sha256 })
  }
  if (REQUIRED.some(name => !records.has(name)) || Number(records.has('station-demand.json')) + Number(records.has('station-demand-statistics.json')) !== 1 || !records.has('snapshot.json')) throw new Error('地图快照文件集合不完整')
  return { kind: 'snapshot', records }
}

export function mapSource(): Promise<MapSource> {
  return sourcePromise ??= readMapSource()
}

export async function activeSnapshot(): Promise<Map<string, Artifact>> {
  const result = await mapSource()
  if (result.kind === 'image') throw new Error('历史任务仅提供地图图片')
  return result.records
}

export async function loadSnapshotJson<T>(fileName: string): Promise<T> {
  const snapshot = await activeSnapshot()
  const artifact = snapshot.get(fileName)
  if (!artifact) throw new Error(`当前快照未包含 ${fileName}`)
  const response = await fetch(artifact.url, { cache: 'no-cache' })
  if (!response.ok) throw new Error(`加载 ${fileName} 失败（HTTP ${response.status}）`)
  const bytes = await response.arrayBuffer()
  const hash = sha256(new Uint8Array(bytes))
  if (hash !== artifact.sha256 || (artifact.size !== undefined && artifact.size !== bytes.byteLength)) throw new Error(`快照文件校验失败：${fileName}`)
  return JSON.parse(new TextDecoder().decode(bytes)) as T
}

export async function demandFileName(): Promise<string> {
  const snapshot = await activeSnapshot()
  return snapshot.has('station-demand.json') ? 'station-demand.json' : 'station-demand-statistics.json'
}
