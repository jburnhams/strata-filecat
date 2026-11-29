// The mock server: MSW handlers for every endpoint the app calls, answering like a healthy server.
// One set serves the jsdom tests (Node, tests/utils/server.ts), Storybook (a service worker,
// .storybook/preview.tsx) and the visual suite (Node, strata-visual.config.ts), so the app's real
// fetch, query and DataView code runs in all three and nothing is a module mock.
//
// The named handlers below each replace one route to put a test, story or screenshot into another
// state: `server.use(filesError)` in a test, `msw.use(filesError)` in a story's beforeEach,
// `states: { error: [filesError] }` in the visual config.
import { delay, HttpResponse, http } from 'msw'
import type { FileItem, Settings } from '../api'
import { collections, defaultSettings, initialFiles, manyFiles, systemStatus } from './fixtures'

/** What the mock server holds. Writes change it, so a test can save a setting and see it kept. */
export const mock = {
  settings: { ...defaultSettings } as Settings,
  files: [...initialFiles] as FileItem[],
}

/** Back to the healthy state: call between tests and stories. */
export function resetMock() {
  mock.settings = { ...defaultSettings }
  mock.files = [...initialFiles]
}

// Matched as paths, so they answer whatever origin and base the app runs under.
const at = (path: string) => `*${path}`

/** The endpoints, as the server's paths (src/filecat/server/app.py; the same keys as api.generated.ts). */
export const paths = {
  health: '/api/health',
  system: '/api/system',
  settings: '/api/settings',
  collections: '/api/collections',
  files: '/api/files',
  file: '/api/files/:id',
  thumb: '/api/files/:id/thumb',
} as const

const refused = (detail: string, status = 400) => HttpResponse.json({ detail }, { status })

/** The files the query asks for, filtered and sorted as the server does (a sample of its rules, not a copy). */
export function select(url: string, list: FileItem[]) {
  const q = new URL(url).searchParams
  const min = q.get('min_sensitive')
  const max = q.get('max_sensitive')
  const sort = q.get('sort') ?? 'id'
  const out = list.filter(
    f =>
      (!q.get('collection') || f.collection === q.get('collection')) &&
      (!q.get('kind') || f.kind === q.get('kind')) &&
      (!q.get('q') || f.path.toLowerCase().includes(q.get('q')!.toLowerCase())) &&
      (min === null || (f.sensitive !== null && f.sensitive >= Number(min))) &&
      (max === null || (f.sensitive !== null && f.sensitive <= Number(max))),
  )
  if (sort === 'path') out.sort((a, b) => a.path.localeCompare(b.path))
  if (sort === 'size') out.sort((a, b) => b.size - a.size)
  if (sort === 'sensitive') out.sort((a, b) => (b.sensitive ?? -1) - (a.sensitive ?? -1))
  return out
}

/** One page of a list, as the server pages it: a cursor (the offset, opaque to the app), a total on the first page. */
export function page(url: string, list: FileItem[]) {
  const q = new URL(url).searchParams
  const after = q.get('after')
  const limit = Number(q.get('limit') ?? 50)
  const start = after === null ? 0 : Number(after)
  if (Number.isNaN(start)) return null
  const items = list.slice(start, start + limit)
  return { items, next: start + limit < list.length ? String(start + limit) : null, total: after === null ? list.length : null }
}

// A picture for a file: a flat panel whose shade comes from its id, a plain grey while it is blurred.
const panel = (id: number, blurred: boolean) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240"><rect width="320" height="240" fill="${
    blurred ? '#8a8a8a' : `hsl(${(id * 47) % 360} 45% 62%)`
  }"/></svg>`

export const handlers = [
  http.get(at(paths.health), () => HttpResponse.json({ ok: true, version: systemStatus().version, commit: systemStatus().commit })),
  http.get(at(paths.system), () => HttpResponse.json(systemStatus())),
  http.get(at(paths.settings), () => HttpResponse.json(mock.settings)),
  http.put(at(paths.settings), async ({ request }) => {
    const body = (await request.json()) as Partial<Settings>
    if (body.sensitive_threshold !== undefined && (body.sensitive_threshold < 0 || body.sensitive_threshold > 1))
      return refused('sensitive_threshold: must be between 0 and 1')
    mock.settings = { ...mock.settings, ...body }
    return HttpResponse.json(mock.settings)
  }),
  http.get(at(paths.collections), () => HttpResponse.json(collections)),
  http.get(at(paths.files), ({ request }) => {
    const p = page(request.url, select(request.url, mock.files))
    return p ? HttpResponse.json(p) : refused('bad cursor')
  }),
  http.get(at(paths.thumb), ({ params, request }) => {
    const f = mock.files.find(x => x.id === Number(params.id))
    if (!f) return refused('no such file', 404)
    if (f.kind === 'other') return refused('not a picture or video', 404)
    const reveal = new URL(request.url).searchParams.get('reveal') === 'true'
    return new HttpResponse(panel(f.id, f.blurred && !reveal), { headers: { 'Content-Type': 'image/svg+xml' } })
  }),
  http.get(at(paths.file), ({ params }) => {
    const f = mock.files.find(x => x.id === Number(params.id))
    if (!f) return refused('no such file', 404)
    return HttpResponse.json({ file: f, copies: f.sha256 ? mock.files.filter(x => x.sha256 === f.sha256 && x.id !== f.id) : [] })
  }),
]

// States for tests, stories and screenshots, each replacing one route.

/** The file list never answers: the skeleton stays up. */
export const filesLoading = http.get(at(paths.files), async () => {
  await delay('infinite')
  return HttpResponse.json({ items: [], next: null, total: 0 })
})
/** The file list fails. */
export const filesError = http.get(at(paths.files), () => refused('The catalogue could not be read.', 500))
/** A catalogue with nothing in it. */
export const filesEmpty = http.get(at(paths.files), () => HttpResponse.json({ items: [], next: null, total: 0 }))
/** Hundreds of files, to page through. */
export const filesMany = (count: number) => {
  const list = manyFiles(count)
  return http.get(at(paths.files), ({ request }) => HttpResponse.json(page(request.url, select(request.url, list))))
}
/** Settings refuse a save. */
export const settingsRefused = http.put(at(paths.settings), () => refused('sensitive_threshold: must be between 0 and 1'))
