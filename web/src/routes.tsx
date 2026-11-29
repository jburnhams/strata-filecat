// The app's route tree, in its own module so the app (main.tsx), the jsdom tests (renderRoutes from
// strata-react/testing) and the stories build their routers from the same objects: a test that
// hand-copied the tree would keep passing after the app's routes changed.
//
// Routes are real paths (/system, /settings?tab=appearance), not #hashes: the server answers every
// page path with the app (src/filecat/server/app.py), so a reload or a shared link opens that screen,
// and anything a person would link to (a filter, a tab, the open picture) lives in the URL's search.
import type { RouteObject } from 'react-router'
import { BrowseScreen } from './screens/BrowseScreen'
import { DuplicatesScreen } from './screens/DuplicatesScreen'
import { Layout } from './screens/Layout'
import { NotFoundScreen } from './screens/NotFoundScreen'
import { SettingsScreen } from './screens/SettingsScreen'
import { SystemScreen } from './screens/SystemScreen'

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <BrowseScreen /> },
      { path: 'duplicates', element: <DuplicatesScreen /> },
      { path: 'system', element: <SystemScreen /> },
      { path: 'settings', element: <SettingsScreen /> },
      { path: '*', element: <NotFoundScreen /> },
    ],
  },
]
