import type { CharacterDetail, CharacterSummary, Dictionary, Paged, RegionNode } from './types'

export class ApiError extends Error {
  code: string
  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

async function get<T>(url: string): Promise<T> {
  const resp = await fetch(url)
  const data = await resp.json()
  if (!resp.ok) {
    throw new ApiError(data?.error?.code || 'internal', data?.error?.message || `HTTP ${resp.status}`)
  }
  return data as T
}

export const api = {
  dictionaries: () => get<{ results: Dictionary[] }>('/api/dictionaries'),
  regions: () => get<{ results: RegionNode[] }>('/api/regions'),
  search: (q: string, page = 1) =>
    get<Paged<CharacterSummary>>(`/api/characters?q=${encodeURIComponent(q)}&page=${page}`),
  character: (id: number | string) => get<CharacterDetail>(`/api/characters/${id}`),
}
