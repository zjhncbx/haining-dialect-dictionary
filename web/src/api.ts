import type { CharacterDetail, CharacterSummary, Dictionary, Paged, RegionNode } from './types'

export class ApiError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

/** 静态预览模式：GitHub Pages 只托管构建产物，读 static-data/*.json（由 tools/export_static.py 生成）。 */
const STATIC = import.meta.env.VITE_DATA_MODE === 'static'
const BASE = import.meta.env.BASE_URL || '/'
const PAGE_SIZE = 20

async function get<T>(url: string): Promise<T> {
  const resp = await fetch(url)
  const data = await resp.json()
  if (!resp.ok) {
    throw new ApiError(data?.error?.code || 'internal', data?.error?.message || `HTTP ${resp.status}`)
  }
  return data as T
}

async function staticGet<T>(file: string): Promise<T> {
  const resp = await fetch(`${BASE}static-data/${file}`)
  if (!resp.ok) {
    throw new ApiError(
      resp.status === 404 ? 'not_found' : 'internal',
      resp.status === 404 ? '未找到这条记录' : `HTTP ${resp.status}`,
    )
  }
  return (await resp.json()) as T
}

// 与 server/api/common.py 的 normalize_key / db dict_char_key() 同口径：
// NFKC → 半角标点归全角 → 去空白 → 小写
const HALF_TO_FULL: Record<string, string> = {
  ',': '，', ';': '；', ':': '：', '?': '？', '!': '！', '(': '（', ')': '）', '~': '～',
}

function normalizeKey(text: string): string {
  return (text || '')
    .normalize('NFKC')
    .replace(/[,;:?!()~]/g, (c) => HALF_TO_FULL[c] || c)
    .replace(/\s+/g, '')
    .toLowerCase()
}

let indexCache: CharacterSummary[] | null = null

async function loadIndex(): Promise<CharacterSummary[]> {
  if (!indexCache) indexCache = await staticGet<CharacterSummary[]>('index.json')
  return indexCache
}

async function staticSearch(
  q: string,
  scope: 'entry' | 'meaning' = 'entry',
  page = 1,
): Promise<Paged<CharacterSummary>> {
  const key = normalizeKey(q)
  if (!key) throw new ApiError('bad_request', 'q 归整后为空')
  const list = await loadIndex()
  const plain = (s: string) => s.replace(/[0-9]/g, '')
  const hits = list
    .map((r) => {
      if (scope === 'meaning') {
        const matched = (r.meanings || []).filter((m) =>
          [normalizeKey(m.t), normalizeKey(m.s)].some((n) => n.includes(key)),
        )
        const exact = matched.some((m) =>
          [normalizeKey(m.t), normalizeKey(m.s)].some((n) => n === key),
        )
        return { r, exact, prefix: matched.length > 0, matched }
      }
      const k = normalizeKey(r.char_key)
      const ks = normalizeKey(r.char_key_s)
      const rt = normalizeKey(r.replace_character_t || '')
      const rs = normalizeKey(r.replace_character_s || '')
      const vcs = (r.variant_characters || []).map(normalizeKey).filter(Boolean)
      const prons = (r.prons || []).map(normalizeKey)
      const headExact = k === key || ks === key || (!!rt && rt === key) || (!!rs && rs === key)
      const variantExact = vcs.some((v) => v === key)
      const pinyinExact = prons.some((p) => p === key || plain(p) === key)
      const prefix =
        k.startsWith(key) || ks.startsWith(key)
        || (!!rt && rt.startsWith(key)) || (!!rs && rs.startsWith(key))
        || vcs.some((v) => v.startsWith(key))
        || prons.some((p) => p.startsWith(key) || plain(p).startsWith(key))
      return { r, exact: headExact || variantExact || pinyinExact, prefix, matched: [] }
    })
    .filter((x) => x.exact || x.prefix)
    .sort((a, b) => Number(b.exact) - Number(a.exact))
    .map((x) => ({
      ...x.r,
      matched_by: x.exact ? 'exact' : 'prefix',
      matched_meanings: x.matched,
    }) as CharacterSummary)

  const start = (page - 1) * PAGE_SIZE
  return {
    count: hits.length,
    next: start + PAGE_SIZE < hits.length ? '' : null,
    previous: page > 1 ? '' : null,
    results: hits.slice(start, start + PAGE_SIZE),
  }
}

export const api = {
  dictionaries: () =>
    STATIC ? staticGet<{ results: Dictionary[] }>('dictionaries.json') : get<{ results: Dictionary[] }>('/api/dictionaries'),
  regions: () =>
    STATIC ? staticGet<{ results: RegionNode[] }>('regions.json') : get<{ results: RegionNode[] }>('/api/regions'),
  search: (q: string, page = 1, scope: 'entry' | 'meaning' = 'entry') =>
    STATIC
      ? staticSearch(q, scope, page)
      : get<Paged<CharacterSummary>>(
          `/api/characters?q=${encodeURIComponent(q)}&page=${page}&scope=${scope}`,
        ),
  character: (id: number | string) =>
    STATIC ? staticGet<CharacterDetail>(`entries/${id}.json`) : get<CharacterDetail>(`/api/characters/${id}`),
}
