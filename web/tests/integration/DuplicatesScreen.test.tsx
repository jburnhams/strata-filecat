import { describe, expect, it } from 'vite-plus/test'
import { HttpResponse, http } from 'msw'
import { duplicatesEmpty, duplicatesError } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

// the list appears once the first page has loaded
const sets = async () => within(await screen.findByRole('list', { name: 'Sets of identical files' }))

describe('Duplicates', () => {
  it('lists each set with how much keeping one would free, the most wasteful first', async () => {
    openApp('/duplicates')
    expect(await (await sets()).findByText(/^3\sidentical copies, 3\.2\sMB each$/)).toBeInTheDocument()
    expect((await sets()).getByText(/^Keeping one would free 6\.4\sMB\.$/)).toBeInTheDocument()
    expect((await sets()).getByText(/^2\sidentical copies, 2\.5\sMB each$/)).toBeInTheDocument()
    expect(screen.getByText(/2\ssets shown/)).toBeInTheDocument()
  })

  it('lists where the copies are and opens one in Browse', async () => {
    openApp('/duplicates')
    const where = (await (await sets()).findAllByRole('list', { name: 'Where the copies are' }))[1]
    expect(within(where).getByText('phone-backup / IMG_0101.jpg')).toBeInTheDocument()
    expect(within(where).getByText('chat-export / IMG_0101.jpg')).toBeInTheDocument()
    expect(within(where).getByRole('link', { name: 'Open IMG_0101.jpg from chat-export in Browse' })).toHaveAttribute('href', '/?view=12')
  })

  it('narrows to one collection, and to sets that span collections, in the URL', async () => {
    const { user, router } = openApp('/duplicates')
    await (await sets()).findByText(/^3\sidentical copies, 3\.2\sMB each$/)
    await user.selectOptions(screen.getByRole('combobox', { name: 'Collection' }), 'chat-export')
    expect(await screen.findByText('No duplicates')).toBeInTheDocument()
    expect(router.state.location.search).toBe('?collection=chat-export')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Collection' }), '')
    await user.click(screen.getByRole('switch', { name: /Only sets that span collections/ }))
    await waitFor(() => expect(router.state.location.search).toBe('?across=1'))
    expect(await (await sets()).findByText(/^2\sidentical copies, 2\.5\sMB each$/)).toBeInTheDocument()
    await user.click(screen.getByRole('switch', { name: /Only sets that span collections/ }))
    await waitFor(() => expect(router.state.location.search).toBe(''))
  })

  it('says when nothing is stored twice, and when the catalogue cannot be read', async () => {
    server.use(duplicatesEmpty)
    const { unmount } = openApp('/duplicates')
    expect(await screen.findByText('No duplicates')).toBeInTheDocument()
    unmount()
    server.use(duplicatesError)
    openApp('/duplicates')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (500)')
  })
  it('draws a set of files that are not pictures with a plain tile, and says how many more copies there are', async () => {
    const file = (id: number) => ({
      id,
      collection: 'docs',
      root: 'main',
      path: `notes/${id}.txt`,
      name: `${id}.txt`,
      size: 1_000,
      sha256: 'b'.repeat(64),
      mtime: null,
      kind: 'other' as const,
      sensitive: null,
      blurred: false,
      frames: null,
      phash: null,
      width: null,
      height: null,
    })
    const files = [1, 2, 3, 4, 5, 6].map(file)
    server.use(
      http.get('*/api/duplicates', () =>
        HttpResponse.json({
          items: [
            { sha256: 'b'.repeat(64), size: 1_000, copies: 8, wasted: 7_000, files },
            {
              sha256: 'c'.repeat(64),
              size: 900,
              copies: 2,
              wasted: 900,
              files: [{ ...file(9), kind: 'image' as const, name: 'p.jpg', path: 'p.jpg', sensitive: 0.9, blurred: true }],
            },
          ],
          next: null,
          total: null,
        }),
      ),
    )
    const { user } = openApp('/duplicates')
    const where = (await screen.findAllByRole('list', { name: 'Where the copies are' }))[0]
    expect(within(where).getByText('and 2 more copies')).toBeInTheDocument()
    expect(within(where).queryByRole('link', { name: /Open 1\.txt/ })).toBeNull() // a text file has no picture to open in Browse
    // a sensitive picture leading a set is covered, and shown on request
    await user.click(screen.getByRole('button', { name: 'Show p.jpg' }))
    expect(screen.getByRole('button', { name: 'Hide p.jpg' })).toBeInTheDocument()
  })
})
