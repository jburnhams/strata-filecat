import { describe, expect, it } from 'vite-plus/test'
import { filesEmpty, filesError, filesMany } from '../../src/mocks/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

// With scroll="page" InfiniteList is a plain list; items carry data-index, the next-page row does not.
const list = () => screen.getByRole('list', { name: 'Files' })
const shown = () => [...list().querySelectorAll<HTMLElement>('[data-index]')].length
const tile = (name: string, from = 'phone-backup') => `Open ${name} from ${from}`

describe('Browse', () => {
  it('filters by a range of sensitive score, held in the URL when the change ends', async () => {
    const { user, router } = openApp('/')
    await screen.findByRole('button', { name: tile('IMG_0101.jpg') })
    const low = screen.getByRole('slider', { name: 'At least Sensitive score' })
    low.focus()
    await user.keyboard(
      '{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}{ArrowRight}',
    )
    await waitFor(() => expect(router.state.location.search).toBe('?score=0.9-1'))
    await waitFor(() => expect(shown()).toBe(2))
    low.focus()
    await user.keyboard('{Home}')
    await waitFor(() => expect(router.state.location.search).toBe(''))
  })

  it('lists every file with its name under the picture', async () => {
    openApp('/')
    expect(await screen.findByRole('button', { name: tile('IMG_0101.jpg') })).toBeInTheDocument()
    expect(shown()).toBe(14)
    expect(screen.getByText('notes.txt')).toBeInTheDocument()
  })

  it('covers a sensitive picture with its reason and a Show button, and shows it when asked', async () => {
    const { user } = openApp('/')
    await screen.findByRole('button', { name: tile('IMG_0102.jpg') })
    expect(screen.getAllByText(/^Sensitive: /)).toHaveLength(3)
    await user.click(screen.getByRole('button', { name: 'Show IMG_0102.jpg' }))
    expect(screen.getByRole('button', { name: 'Hide IMG_0102.jpg' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Hide IMG_0102.jpg' }))
    expect(screen.getByRole('button', { name: 'Show IMG_0102.jpg' })).toBeInTheDocument()
  })

  it('shows every sensitive picture with the switch, and covers them again', async () => {
    const { user } = openApp('/')
    await screen.findByRole('button', { name: tile('IMG_0102.jpg') })
    await user.click(screen.getByRole('switch', { name: /Show sensitive pictures/ }))
    expect(screen.getAllByRole('button', { name: /^Hide / })).toHaveLength(3)
    await user.click(screen.getByRole('switch', { name: /Show sensitive pictures/ }))
    expect(screen.queryByRole('button', { name: /^Hide / })).toBeNull()
  })

  it('narrows by collection, kind and name, all in the URL', async () => {
    const { user, router } = openApp('/')
    await screen.findByRole('button', { name: tile('IMG_0101.jpg') })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Collection' }), 'chat-export')
    await waitFor(() => expect(shown()).toBe(4))
    expect(router.state.location.search).toBe('?collection=chat-export')
    await user.selectOptions(screen.getByRole('combobox', { name: 'Show' }), 'video')
    expect(await screen.findByText('No files match')).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: 'Collection' }), '')
    await waitFor(() => expect(screen.getByRole('button', { name: tile('Holiday.mp4') })).toBeInTheDocument())
    expect(shown()).toBe(1)
    await user.selectOptions(screen.getByRole('combobox', { name: 'Show' }), 'all')
    await user.type(screen.getByRole('searchbox', { name: 'Name contains' }), 'wa000')
    await waitFor(() => expect(shown()).toBe(3))
    expect(router.state.location.search).toBe('?q=wa000')
  })

  it('does not submit the filter form on Enter, the filters apply as they change', async () => {
    const { user, router } = openApp('/')
    await screen.findByRole('button', { name: tile('IMG_0101.jpg') })
    await user.type(screen.getByRole('searchbox', { name: 'Name contains' }), 'wa{Enter}')
    expect(router.state.location.search).toBe('?q=wa')
  })

  it('opens from a link already filtered and sorted', async () => {
    openApp('/?sort=sensitive&score=0.9-1')
    await screen.findByRole('button', { name: tile('WA0002.jpg', 'chat-export') })
    expect(shown()).toBe(2)
    const names = [...list().querySelectorAll('[data-index] p')].map(p => p.textContent)
    expect(names).toEqual(['WA0002.jpg', 'IMG_0102.jpg'])
  })

  it('opens a picture in the lightbox with its facts and copies, and the address holds it', async () => {
    const { user, router } = openApp('/')
    await user.click(await screen.findByRole('button', { name: tile('IMG_0101.jpg') }))
    const dialog = await screen.findByRole('dialog')
    expect(router.state.location.search).toBe('?view=1')
    expect(await within(dialog).findByText('One identical copy')).toBeInTheDocument()
    expect(within(dialog).getByText(/chat-export \/ IMG_0101\.jpg/)).toBeInTheDocument()
  })

  it('opens a linked picture that is not on the loaded page', async () => {
    server.use(filesMany(150))
    openApp('/?view=1')
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText('One identical copy')).toBeInTheDocument()
    expect(within(dialog).getAllByText('IMG_0101.jpg', { exact: false }).length).toBeGreaterThan(0)
  })

  it('lists look-alikes beside a picture and opens one', async () => {
    const { user, router } = openApp('/')
    await user.click(await screen.findByRole('button', { name: tile('IMG_0101.jpg') }))
    const dialog = await screen.findByRole('dialog')
    const alikes = await within(dialog).findByRole('list', { name: 'Look-alike pictures' })
    expect(within(alikes).getByText('3 bits apart')).toBeInTheDocument()
    // a sensitive look-alike is covered like any other sensitive picture, and shown on request
    await user.click(await within(alikes).findByRole('button', { name: 'Show IMG_0104.heic' }))
    expect(within(alikes).getByRole('button', { name: 'Hide IMG_0104.heic' })).toBeInTheDocument()
    await user.click(within(alikes).getByRole('button', { name: tile('IMG_0103.jpg') }))
    await waitFor(() => expect(router.state.location.search).toBe('?view=3'))
  })

  it('says when a picture has no look-alikes', async () => {
    const { user } = openApp('/?view=2')
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText(/No other picture is within 8 bits/)).toBeInTheDocument()
    void user
  })

  it('does not open a lightbox for a file that is not a picture', async () => {
    const { user, router } = openApp('/')
    await user.click(await screen.findByRole('button', { name: tile('notes.txt') }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(router.state.location.search).toBe('')
  })

  it('reads a long catalogue a page at a time', async () => {
    server.use(filesMany(150))
    const { user } = openApp('/')
    const more = await screen.findByRole('button', { name: 'Show more files' })
    expect(shown()).toBe(60)
    await user.click(more)
    await waitFor(() => expect(shown()).toBe(120))
  })

  it('says when nothing matches, and when the catalogue cannot be read', async () => {
    server.use(filesEmpty)
    openApp('/')
    expect(await screen.findByText('No files match')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(filesError)
    openApp('/')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (500)')
  })
})
