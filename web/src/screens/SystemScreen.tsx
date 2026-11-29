// The one question: "Is the app healthy, and where does it keep things?" The read is strata-python's shared GET /api/system
// (version, commit, start time, each folder with its disk); the panel is strata-react's, so every strata app's system page reads
// alike. It is polled, and a poll that fails keeps the last readings on screen and says how old they are.
import { PageHeader, SystemPanel, useSystemInfo } from 'strata-react'

export function SystemScreen() {
  const load = useSystemInfo()
  return (
    <>
      <PageHeader title="System" scope="This computer, checked every minute" />
      <SystemPanel load={load} />
    </>
  )
}
