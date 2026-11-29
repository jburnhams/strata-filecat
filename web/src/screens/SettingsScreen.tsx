// The one question: "How is the app set up, and how do I change it?" Two tabs whose choice lives in the URL (?tab=appearance).
// General is a form over the server's settings: the fields start from what the server holds (rendered inside DataView's ready
// state, so they are never blank while loading), problems are said under the field they belong to, and saving is one
// AsyncButton through Saving… and Saved. The threshold is what the server blurs at, so it applies to the next picture asked
// for. Appearance is Strata's ColorSchemeChoice, which ThemeProvider (main.tsx) keeps in this browser.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import {
  AsyncButton,
  ColorSchemeChoice,
  DataView,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Skeleton,
  Slider,
  Tabs,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, type Settings } from '../api'

const tabs = [
  { value: 'general', label: 'General' },
  { value: 'appearance', label: 'Appearance' },
]

export function SettingsScreen() {
  return (
    <>
      <PageHeader title="Settings" scope="Saved on this computer, for every browser that opens the app" />
      <Tabs param="tab" items={tabs} label="Settings">
        {tab => (tab === 'appearance' ? <Appearance /> : <General />)}
      </Tabs>
    </>
  )
}

function General() {
  const load = useLoad({ queryKey: keys.settings, queryFn: () => api.get('/api/settings') })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<FormSkeleton />}
      empty={<EmptyState title="No settings">The server sent none.</EmptyState>}
    >
      {s => <SettingsForm current={s} />}
    </DataView>
  )
}

/** Mirrors the form: the slider with its hint, the model field, then the button. */
function FormSkeleton() {
  return (
    <div className="grid max-w-xl gap-6" aria-hidden>
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-16 w-full" />
      <Skeleton className="h-(--control-h) w-32" />
    </div>
  )
}

export function SettingsForm({ current }: { current: Settings }) {
  const queryClient = useQueryClient()
  const [threshold, setThreshold] = useState(current.sensitive_threshold)
  const [model, setModel] = useState(current.sensitive_model)

  const save = useAsyncAction(
    async () => {
      await api.put('/api/settings', { json: { sensitive_threshold: threshold, sensitive_model: model.trim() } })
      // Everything that shows a score or a blur reads again.
      await queryClient.invalidateQueries()
    },
    { validate: () => ({ sensitive_model: model.trim() ? undefined : 'Enter the key of the model whose scores to show.' }) },
  )

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void save.run()
  }

  return (
    <form onSubmit={onSubmit} noValidate className="grid max-w-xl gap-6">
      <Field
        label="Blur pictures scored at or above"
        hint="Applied by the server, so a picture's address is blurred too. 0.5 is the usual line."
      >
        <Slider value={threshold} onChange={setThreshold} min={0} max={1} step={0.05} editable />
      </Field>
      <Field
        label="Scores from model"
        hint="The model key the sensitive scores were made with (filecat sensitive --model)."
        error={save.fieldErrors.sensitive_model}
      >
        <Input
          value={model}
          onChange={e => {
            setModel(e.target.value)
            save.clearFieldError('sensitive_model')
          }}
          autoComplete="off"
        />
      </Field>
      <p className="type-body-sm text-muted-foreground">
        Thumbnails are kept in <span className="font-mono text-foreground">{current.thumb_cache}</span> (change it in the settings file or
        with FILECAT_THUMB_CACHE).
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <AsyncButton
          type="submit"
          variant="default"
          phase={save.phase}
          error={save.error}
          labels={{ idle: 'Save settings', pending: 'Saving…', done: 'Saved' }}
        />
        {save.phase === 'error' && <p className="type-body-sm text-danger">{save.error} The settings were not changed.</p>}
      </div>
    </form>
  )
}

function Appearance() {
  return (
    <div className="grid max-w-xl gap-3">
      <ColorSchemeChoice legend="Colour scheme" />
    </div>
  )
}
