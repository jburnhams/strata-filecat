import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen } from '../utils/render'

describe('System', () => {
  it('shows the server, its folders and the disk they are on', async () => {
    openApp('/system')
    expect(await screen.findByText('0.1.0', { exact: false })).toBeInTheDocument()
    expect(screen.getAllByText(/\.filecat/).length).toBeGreaterThan(0)
  })
})
