// The one question: "What is stored more than once, and what would it free?" Sets of files with identical content (same
// SHA-256), the most wasted space first, read a page at a time over the server's cursor. The finding is the filter's, so a
// person can look at one collection or only at sets that span collections (a backup and the library it came from). A set
// shows its first copies and how much keeping one would free; each file opens in Browse, in its lightbox. It only reads:
// nothing here deletes or moves a file.
import { Files } from 'lucide-react'
import { useMemo } from 'react'
import { useSearchParams } from 'react-router'
import {
  apiPage,
  Concealed,
  DataView,
  EmptyState,
  Field,
  format,
  InfiniteList,
  NativeSelect,
  PageHeader,
  Skeleton,
  Switch,
  TextLink,
  Thumbnail,
  useInfiniteLoad,
  useLoad,
  useRevealed,
} from 'strata-react'
import { api, DUPLICATES_PAGE_SIZE, type DuplicateGroup, keys, thumbUrl } from '../api'

function GroupSkeleton() {
  return (
    <ul className="grid gap-4" aria-hidden>
      {[0, 1, 2].map(i => (
        <li key={i}>
          <Skeleton className="h-28 w-full" />
        </li>
      ))}
    </ul>
  )
}

function Group({ g, reveal }: { g: DuplicateGroup; reveal: ReturnType<typeof useRevealed> }) {
  const first = g.files[0]
  const key = `g${g.sha256}`
  const more = g.copies - g.files.length
  return (
    <div className="grid gap-4 rounded-surface border border-border p-3 sm:grid-cols-[10rem_1fr]">
      {first && first.kind !== 'other' ? (
        <Concealed
          concealed={first.blurred}
          reason={first.sensitive === null ? 'Sensitive' : `Sensitive: ${first.sensitive.toFixed(2)}`}
          label={first.name}
          revealed={reveal.isRevealed(key)}
          onRevealedChange={v => reveal.set(key, v)}
        >
          <Thumbnail
            src={thumbUrl(first.id, 'small', first.blurred && reveal.isRevealed(key))}
            alt={first.name}
            missing="No picture"
            aspect="4/3"
          />
        </Concealed>
      ) : (
        <div className="grid aspect-[4/3] place-items-center rounded-surface bg-muted" aria-hidden>
          <Files className="size-8 text-muted-foreground" />
        </div>
      )}
      <div className="grid content-start gap-2">
        <h3 className="type-label">
          {format.count(g.copies, 'identical copy', 'identical copies')}, {format.bytes(g.size)} each
        </h3>
        <p className="type-body-sm text-muted-foreground">Keeping one would free {format.bytes(g.wasted)}.</p>
        <ul className="grid gap-1 type-body-sm" aria-label="Where the copies are">
          {g.files.map(f => (
            <li key={f.id} className="flex min-w-0 gap-2">
              <span className="truncate" title={`${f.collection} / ${f.path}`}>
                {f.collection} / {f.path}
              </span>
              {f.kind !== 'other' && (
                <TextLink to={`/?view=${f.id}`} aria-label={`Open ${f.name} from ${f.collection} in Browse`}>
                  Open
                </TextLink>
              )}
            </li>
          ))}
          {more > 0 && <li className="text-muted-foreground">and {format.count(more, 'more copy', 'more copies')}</li>}
        </ul>
      </div>
    </div>
  )
}

export function DuplicatesScreen() {
  const [params, setParams] = useSearchParams()
  const collection = params.get('collection') ?? ''
  const across = params.get('across') === '1'
  const collections = useLoad({ queryKey: keys.collections, queryFn: () => api.get('/api/collections') })
  const groups = useInfiniteLoad({
    queryKey: keys.duplicates(collection, across),
    queryFn: ({ cursor, signal }) =>
      api.get('/api/duplicates', {
        query: { collection: collection || null, across, after: cursor ?? null, limit: DUPLICATES_PAGE_SIZE },
        signal,
      }),
    itemKey: (g: DuplicateGroup) => g.sha256,
    ...apiPage<DuplicateGroup>(),
  })
  const reveal = useRevealed()
  const setAcross = (on: boolean) =>
    setParams(
      p => {
        const next = new URLSearchParams(p)
        if (on) next.set('across', '1')
        else next.delete('across')
        return next
      },
      { replace: true },
    )
  const loaded = useMemo(() => (groups.status === 'ready' ? groups.data : []), [groups])
  const finding =
    groups.status === 'ready'
      ? `${format.count(loaded.length, 'set')} shown, ${format.bytes(loaded.reduce((n, g) => n + g.wasted, 0))} to free`
      : undefined

  return (
    <>
      <PageHeader
        title="Duplicates"
        scope="Files stored more than once, most wasteful first"
        finding={finding ? { text: finding } : undefined}
      />
      <div className="grid gap-4 sm:max-w-xl">
        <DataView
          state={collections}
          isEmpty={list => list.length === 0}
          skeleton={<Skeleton className="h-(--control-h) w-full" />}
          empty={<EmptyState title="No collections">Add a collection with filecat collection add, then scan it.</EmptyState>}
        >
          {list => (
            <Field label="Collection">
              <NativeSelect param="collection" paramDefault="">
                <option value="">All collections</option>
                {list.map(c => (
                  <option key={c.name} value={c.name}>
                    {c.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
          )}
        </DataView>
        <Switch
          label="Only sets that span collections"
          detail="Copies in more than one collection, such as a backup and its source."
          on={across}
          onChange={setAcross}
        />
      </div>
      <InfiniteList
        state={groups}
        label="Sets of identical files"
        moreLabel="Show more sets"
        skeleton={<GroupSkeleton />}
        moreSkeleton={<GroupSkeleton />}
        empty={
          <EmptyState title="No duplicates">
            No two files here have the same content. Files are compared by SHA-256, so run filecat hash first if some have none.
          </EmptyState>
        }
        scroll="page"
        listClassName="grid gap-4"
      >
        {g => <Group g={g} reveal={reveal} />}
      </InfiniteList>
    </>
  )
}
