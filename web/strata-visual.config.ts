// The visual suite, run by strata-react's own runner (`strata-visual`, from strata-react/visual):
// Playwright Chromium screenshots, light and dark, compared with committed baselines in
// tests/visual/baselines/ by pixelmatch. Two targets:
//
// - storybook: every story of the built Storybook (each screen in each server state);
// - app: the production build served as the Python server would (history fallback), each route at
//   a wide and a phone viewport, with every request answered in Node by the same MSW handlers the
//   jsdom tests use. Route states here are the ones a story cannot reach without a click: the switch
//   that shows every sensitive picture. None of them writes to the mock server, so shots cannot
//   affect each other.
//
// `npm run test:visual` builds both and compares; `npm run test:visual:update` writes new
// baselines. Look at a diff in tests/visual/output/ before accepting it.
import { defineVisualConfig } from 'strata-react/visual'
import { handlers } from './src/mocks/handlers'

export default defineVisualConfig({
  storybook: 'storybook-static',
  app: {
    dir: 'dist-visual',
    handlers,
    viewports: ['wide', 'phone'],
    routes: [
      // The grid is shot with its first page. Paging a long catalogue is tested in jsdom (tests/integration/BrowseScreen): which
      // rows are in view when the next page lands depends on timing.
      {
        name: 'browse',
        path: '/',
        states: {
          ready: [],
          shown: {
            setup: async page => {
              await page.getByRole('switch', { name: /Show sensitive pictures/ }).press('Space')
              await page
                .getByRole('button', { name: /^Hide / })
                .first()
                .waitFor()
            },
          },
        },
      },
      { name: 'duplicates', path: '/duplicates' },
      // /system is not screenshotted: the panel prints the server's uptime, which changes with the clock.
      { name: 'settings', path: '/settings', states: { general: [], appearance: { path: '/settings?tab=appearance' } } },
    ],
  },
})
