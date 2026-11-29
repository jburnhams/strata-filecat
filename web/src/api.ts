// The server's endpoints, typed from the server itself (`filecat openapi` writes web/openapi.json from the FastAPI routes,
// `npm run api-types` turns it into api.generated.ts, committed and never edited; CI fails a stale file on both sides).
// Reads go through useLoad / useInfiniteLoad and writes through useAsyncAction; both call `api`, a createTypedApi over the
// generated paths. It puts the app's base before every path, so the app works behind a reverse proxy at /<prefix>/.
import { createTypedApi } from 'strata-react'
import type { paths, Schema } from './api.generated'

export type FileItem = Schema<'FileItem'>
export type FileDetail = Schema<'FileDetail'>
export type FilePage = Schema<'Page_FileItem_'>
export type SimilarItem = Schema<'SimilarItem'>
export type DuplicateGroup = Schema<'DuplicateGroup'>
export type DuplicatePage = Schema<'Page_DuplicateGroup_'>
export type Collection = Schema<'CollectionInfo'>
export type Settings = Schema<'FilecatSettings'>
/** `GET /api/system`: strata-python's SystemInfo, as the server sends it. */
export type SystemStatus = Schema<'SystemInfo'>

export const api = createTypedApi<paths>()

/** The query keys the screens share, so a write can invalidate every read it changes. */
export const keys = {
  system: ['system'],
  settings: ['settings'],
  collections: ['collections'],
  files: (filters: Filters) => ['files', filters] as const,
  file: (id: number) => ['files', 'one', id] as const,
  similar: (id: number) => ['files', 'similar', id] as const,
  duplicates: (collection: string, across: boolean) => ['duplicates', collection, across] as const,
} as const

export const SORTS = [
  { value: 'id', label: 'Order found' },
  { value: 'path', label: 'Name' },
  { value: 'size', label: 'Largest first' },
  { value: 'sensitive', label: 'Most sensitive first' },
] as const
export type Sort = (typeof SORTS)[number]['value']

export const KINDS = [
  { value: 'all', label: 'Images, videos and other files' },
  { value: 'image', label: 'Images' },
  { value: 'video', label: 'Videos' },
  { value: 'other', label: 'Other files' },
] as const
export type Kind = (typeof KINDS)[number]['value']

/** What the Browse screen is filtered by: all of it lives in the URL. */
export type Filters = {
  collection: string
  kind: Kind
  q: string
  /** The sensitive score range, 0 to 1 each; `null` for no filter on score. */
  score: readonly [number, number] | null
  sort: Sort
}

export const PAGE_SIZE = 60
export const DUPLICATES_PAGE_SIZE = 20

/** The query string `GET /api/files` takes for these filters (an empty filter is left out). */
export function filesQuery(f: Filters) {
  return {
    collection: f.collection || null,
    q: f.q || null,
    kind: f.kind === 'all' ? null : f.kind,
    min_sensitive: f.score ? f.score[0] : null,
    max_sensitive: f.score ? f.score[1] : null,
    sort: f.sort,
  }
}

/**
 * A picture's address, from the signed links the file item carries (the server serves them from disk, with no database
 * read per picture). A sensitive one is blurred by the server; its clear link comes only with a blurred item and is used
 * when `reveal`. Null for a file with no picture.
 */
export function thumbUrl(f: FileItem, size: 'small' | 'large', reveal: boolean): string | null {
  const shown = size === 'small' ? f.thumb : f.preview
  const clear = size === 'small' ? f.thumb_revealed : f.preview_revealed
  const url = reveal && clear ? clear : shown
  return url ? api.url(url) : null
}
