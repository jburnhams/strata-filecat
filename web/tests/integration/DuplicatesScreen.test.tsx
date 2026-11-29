import { describe, expect, it } from 'vite-plus/test'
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
})
