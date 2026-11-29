import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen } from '../utils/render'

describe('App', () => {
  it('has a menu to every screen, marking the current one', async () => {
    openApp('/system')
    const nav = await screen.findByRole('navigation')
    expect(nav).toHaveTextContent('Browse')
    expect(screen.getByRole('link', { name: 'System' })).toHaveAttribute('aria-current', 'page')
  })

  it('says there is nothing at a path the app has no screen for, and offers the way back', async () => {
    openApp('/old-link')
    expect(await screen.findByText('There is nothing at /old-link')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Browse the catalogue' })).toHaveAttribute('href', '/')
  })
})
