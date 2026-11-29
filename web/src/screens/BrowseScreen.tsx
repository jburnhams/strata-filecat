// The one question: "Which files are these, and which should I look at?" The catalogue can hold hundreds of thousands of
// files, so it is read a page at a time (useInfiniteLoad over the server's cursor, InfiniteList as a grid that scrolls with
// the page) and everything that narrows it lives in the URL, so a filtered view can be linked and survives a reload: collection,
// kind, name text, sensitive-score range and sort. A picture the server has scored as sensitive arrives already blurred
// (the server decides, so a pasted image address shows no more than this page); Concealed adds the reason and a Show button
// for that one tile, and a switch shows them all. Pressing a tile opens the Lightbox on the pictures loaded so far, with the
// file's facts beside it and its identical copies (?view=<id> in the URL).
import { Eye, File as FileIcon, Film } from 'lucide-react'
import { useDeferredValue, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import {
  apiPage,
  Concealed,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  InfiniteList,
  Lightbox,
  type LightboxItem,
  NativeSelect,
  PageHeader,
  PropertyList,
  RangeSlider,
  Skeleton,
  Switch,
  Thumbnail,
  useInfiniteLoad,
  useLightboxUrl,
  useLoad,
  useRevealed,
  type Revealed,
} from 'strata-react'
import {
  api,
  type Collection,
  type FileItem,
  type Filters,
  filesQuery,
  KINDS,
  type Kind,
  keys,
  PAGE_SIZE,
  SORTS,
  type Sort,
  thumbUrl,
} from '../api'

const isKind = (v: string): v is Kind => KINDS.some(k => k.value === v)
const isSort = (v: string): v is Sort => SORTS.some(s => s.value === v)

/** "0.5-1" -> [0.5, 1]; anything else is no filter. */
export function parseScore(raw: string | null): readonly [number, number] | null {
  const m = /^(\d(?:\.\d+)?)-(\d(?:\.\d+)?)$/.exec(raw ?? '')
  if (!m) return null
  const [lo, hi] = [Number(m[1]), Number(m[2])]
  return lo <= hi && hi <= 1 ? [lo, hi] : null
}

/** The filters the URL holds, read the same way by the grid and the controls. */
export function useFilters() {
  const [params, setParams] = useSearchParams()
  const kind = params.get('kind') ?? ''
  const sort = params.get('sort') ?? ''
  const filters: Filters = {
    collection: params.get('collection') ?? '',
    kind: isKind(kind) ? kind : 'all',
    q: params.get('q') ?? '',
    score: parseScore(params.get('score')),
    sort: isSort(sort) ? sort : 'id',
  }
  /** Sets (or, with null or '', removes) one parameter, replacing the history entry: a filter is not a place to go back to. */
  const set = (key: string, value: string | null) =>
    setParams(
      p => {
        const next = new URLSearchParams(p)
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
        return next
      },
      { replace: true },
    )
  return { filters, set }
}

function TileSkeleton() {
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-hidden>
      {Array.from({ length: 10 }, (_, i) => (
        <li key={i}>
          <Skeleton className="aspect-[4/3] w-full" />
        </li>
      ))}
    </ul>
  )
}

/** One file in the grid: its picture (covered when sensitive), or a plain tile when there is no picture to show. */
function Tile({
  file,
  revealed,
  onReveal,
  onOpen,
  caption,
}: {
  file: FileItem
  revealed: boolean
  onReveal: (v: boolean) => void
  onOpen: () => void
  /** Under the picture; default the file's name. */
  caption?: string
}) {
  const visual = file.kind !== 'other'
  const score = file.sensitive === null ? undefined : `Sensitive: ${file.sensitive.toFixed(2)}`
  return (
    <div className="grid gap-1">
      {visual ? (
        <Concealed concealed={file.blurred} reason={score ?? 'Sensitive'} label={file.name} revealed={revealed} onRevealedChange={onReveal}>
          <button
            type="button"
            onClick={onOpen}
            aria-label={`Open ${file.name} from ${file.collection}`}
            className="block w-full cursor-pointer"
          >
            <Thumbnail src={thumbUrl(file.id, 'small', file.blurred && revealed)} alt={file.name} missing="No picture" aspect="4/3">
              {file.kind === 'video' && (
                <span className="absolute top-1 left-1 rounded-control bg-background/85 p-1">
                  <Film aria-hidden className="size-4" />
                </span>
              )}
            </Thumbnail>
          </button>
        </Concealed>
      ) : (
        <button
          type="button"
          onClick={onOpen}
          aria-label={`Open ${file.name} from ${file.collection}`}
          className="grid aspect-[4/3] w-full cursor-pointer place-items-center rounded-surface border border-border bg-muted"
        >
          <FileIcon aria-hidden className="size-8 text-muted-foreground" />
        </button>
      )}
      <p className="truncate type-caption" title={file.path}>
        {caption ?? file.name}
      </p>
    </div>
  )
}

function Filtering({ collections }: { collections: Collection[] }) {
  const { filters, set } = useFilters()
  // The range slider moves freely and asks the server once, when the drag ends.
  const [drag, setDrag] = useState<readonly [number, number] | null>(null)
  const range = drag ?? filters.score ?? ([0, 1] as const)
  return (
    <form role="search" aria-label="Filter files" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" onSubmit={e => e.preventDefault()}>
      <Field label="Collection">
        <NativeSelect param="collection" paramDefault="">
          <option value="">All collections</option>
          {collections.map(c => (
            <option key={c.name} value={c.name}>
              {c.name} ({format.integer(c.files)})
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field label="Show">
        <NativeSelect param="kind" paramDefault="all">
          {KINDS.map(k => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field label="Name contains">
        <Input type="search" value={filters.q} onChange={e => set('q', e.target.value)} autoComplete="off" />
      </Field>
      <Field label="Sort by">
        <NativeSelect param="sort" paramDefault="id">
          {SORTS.map(s => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </NativeSelect>
      </Field>
      <Field
        className="sm:col-span-2 lg:col-span-4"
        label="Sensitive score"
        hint={filters.score ? undefined : 'Any score, including files not scored yet.'}
      >
        <RangeSlider
          value={range}
          onChange={setDrag}
          onChangeEnd={v => {
            setDrag(null)
            set('score', v[0] === 0 && v[1] === 1 ? null : `${v[0]}-${v[1]}`)
          }}
          min={0}
          max={1}
          step={0.05}
          thumbLabels={['At least', 'At most']}
        />
      </Field>
    </form>
  )
}

export function BrowseScreen() {
  const { filters } = useFilters()
  const collections = useLoad({ queryKey: keys.collections, queryFn: () => api.get('/api/collections') })
  const q = useDeferredValue(filters.q)
  const applied: Filters = { ...filters, q }
  const files = useInfiniteLoad({
    queryKey: keys.files(applied),
    queryFn: ({ cursor, signal }) =>
      api.get('/api/files', { query: { ...filesQuery(applied), after: cursor ?? null, limit: PAGE_SIZE }, signal }),
    itemKey: (f: FileItem) => String(f.id),
    ...apiPage<FileItem>(),
  })
  const reveal = useRevealed()
  const loaded: FileItem[] = files.status === 'ready' ? files.data : []
  const pictures = useMemo(() => loaded.filter(f => f.kind !== 'other'), [loaded])
  const [params] = useSearchParams()
  const opening = params.get('view')
  // A link or reload can name a picture on a page that is not loaded: read that file by itself and put it in front of the
  // set, so the lightbox opens on it whatever page of the grid it is on.
  const linkedId = opening !== null && /^\d+$/.test(opening) ? Number(opening) : null
  const loadedHas = linkedId !== null && pictures.some(f => f.id === linkedId)
  const linked = useLoad({
    queryKey: keys.file(linkedId ?? 0),
    queryFn: () => api.get('/api/files/{file_id}', { path: { file_id: linkedId ?? 0 } }),
    enabled: linkedId !== null && !loadedHas && files.status === 'ready',
  })
  const extra = linkedId !== null && !loadedHas && linked.status === 'ready' && linked.data.file.kind !== 'other' ? [linked.data.file] : []
  const items: LightboxItem[] = [...extra, ...pictures].map(f => ({
    id: String(f.id),
    src: thumbUrl(f.id, 'large', f.blurred && reveal.isRevealed(String(f.id))),
    thumb: thumbUrl(f.id, 'small', f.blurred && reveal.isRevealed(String(f.id))),
    label: f.path,
    natural: f.width && f.height ? ([f.width, f.height] as const) : undefined,
  }))
  const lightbox = useLightboxUrl(items)

  return (
    <>
      <PageHeader title="Browse" scope="Files in the catalogue, newest scans last" />
      <DataView
        state={collections}
        isEmpty={list => list.length === 0}
        skeleton={<Skeleton className="h-40 w-full" />}
        empty={<EmptyState title="No collections">Add a collection with filecat collection add, then scan it.</EmptyState>}
      >
        {list => (
          <div className="grid gap-5">
            <Filtering collections={list} />
            <Switch
              label="Show sensitive pictures"
              detail="Unblurs every picture scored at or above the threshold, until you leave this page."
              on={reveal.all}
              onChange={reveal.setAll}
            />
          </div>
        )}
      </DataView>
      <InfiniteList
        state={files}
        label="Files"
        moreLabel="Show more files"
        skeleton={<TileSkeleton />}
        empty={
          <EmptyState title="No files match">
            Change or clear a filter above. A file that has not been scored has no sensitive score, so a score range leaves it out.
          </EmptyState>
        }
        scroll="page"
        listClassName="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5"
      >
        {f => (
          <Tile
            file={f}
            revealed={reveal.isRevealed(String(f.id))}
            onReveal={v => reveal.set(String(f.id), v)}
            onOpen={() => (f.kind === 'other' ? undefined : lightbox.show(String(f.id)))}
          />
        )}
      </InfiniteList>
      <Lightbox
        title="Pictures in this view"
        items={items}
        {...lightbox}
        open={lightbox.open && opening !== null}
        missing="This picture could not be shown."
        strip
        details={item => <FileFacts id={Number(item.id)} onOpen={id => lightbox.show(String(id))} reveal={reveal} />}
      />
    </>
  )
}

/** The facts of one file and its identical copies, read when the lightbox opens on it. */
function FileFacts({ id, onOpen, reveal }: { id: number; onOpen: (id: number) => void; reveal: Revealed }) {
  const load = useLoad({ queryKey: keys.file(id), queryFn: () => api.get('/api/files/{file_id}', { path: { file_id: id } }) })
  return (
    <DataView
      state={load}
      skeleton={<Skeleton className="h-40 w-full" />}
      empty={<EmptyState title="Gone">This file is no longer in the catalogue.</EmptyState>}
      isEmpty={() => false}
    >
      {({ file, copies }) => (
        <div className="grid gap-4">
          <PropertyList
            label="File details"
            items={[
              { term: 'Collection', value: `${file.collection} / ${file.root}` },
              { term: 'Path', value: file.path },
              { term: 'Size', value: format.bytes(file.size) },
              { term: 'Modified', value: file.mtime === null ? null : format.dateTime(new Date(file.mtime * 1000)) },
              { term: 'Dimensions', value: file.width && file.height ? `${file.width} × ${file.height}` : null },
              { term: 'Sensitive', value: file.sensitive === null ? null : file.sensitive.toFixed(2) },
              { term: 'pHash', value: file.phash },
              { term: 'SHA-256', value: file.sha256 },
            ]}
          />
          {copies.length > 0 && (
            <section aria-labelledby="copies" className="grid gap-1">
              <h3 id="copies" className="type-label">
                {copies.length === 1 ? 'One identical copy' : `${copies.length} identical copies`}
              </h3>
              <ul className="grid gap-1 type-body-sm">
                {copies.map(c => (
                  <li key={c.id} className="flex items-center gap-2">
                    <Eye aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                    <span className="truncate" title={c.path}>
                      {c.collection} / {c.path}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <LookAlikes id={file.id} onOpen={onOpen} reveal={reveal} />
        </div>
      )}
    </DataView>
  )
}

/** Files whose pHash is within a few bits of this one's: other sizes, recompressions and formats of the same picture, and near misses. */
function LookAlikes({ id, onOpen, reveal }: { id: number; onOpen: (id: number) => void; reveal: Revealed }) {
  const load = useLoad({ queryKey: keys.similar(id), queryFn: () => api.get('/api/files/{file_id}/similar', { path: { file_id: id } }) })
  return (
    <section aria-labelledby="alikes" className="grid gap-2">
      <h3 id="alikes" className="type-label">
        Look-alikes
      </h3>
      <DataView
        state={load}
        isEmpty={list => list.length === 0}
        skeleton={<Skeleton className="h-20 w-full" />}
        empty={<p className="type-body-sm text-muted-foreground">No other picture is within 8 bits of this one's pHash.</p>}
      >
        {list => (
          <ul className="grid grid-cols-3 gap-2" aria-label="Look-alike pictures">
            {list.map(({ file, distance }) => (
              <li key={file.id}>
                <Tile
                  file={file}
                  revealed={reveal.isRevealed(String(file.id))}
                  onReveal={v => reveal.set(String(file.id), v)}
                  onOpen={() => onOpen(file.id)}
                  caption={distance === 0 ? 'Same pHash' : `${format.count(distance, 'bit', 'bits')} apart`}
                />
              </li>
            ))}
          </ul>
        )}
      </DataView>
    </section>
  )
}
