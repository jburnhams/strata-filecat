import { describe, expect, it } from 'vite-plus/test'
import { settingsRefused } from '../../src/mocks/handlers'
import { openApp, screen } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Settings', () => {
  it('starts the form from what the server holds and saves a change', async () => {
    const { user } = openApp('/settings')
    const model = await screen.findByRole('textbox', { name: 'Scores from model' })
    expect(model).toHaveValue('nsfw-model')
    expect(screen.getByRole('textbox', { name: 'Blur pictures scored at or above, exact value' })).toHaveValue('0.5')
    await user.clear(model)
    await user.type(model, 'better-model')
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText('Saved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.settings.sensitive_model).toBe('better-model')
  })

  it('says under the field what is wrong, saves nothing, and clears the message as it is fixed', async () => {
    const { user } = openApp('/settings')
    const model = await screen.findByRole('textbox', { name: 'Scores from model' })
    await user.clear(model)
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(model).toHaveAccessibleDescription(/Enter the key of the model/)
    expect(mock.settings.sensitive_model).toBe('nsfw-model')
    await user.type(model, 'x')
    expect(model).not.toBeInvalid()
  })

  it('says why the server refused a change', async () => {
    server.use(settingsRefused)
    const { user } = openApp('/settings')
    await user.click(await screen.findByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText(/sensitive_threshold: must be between 0 and 1\.? The settings were not changed\./)).toBeInTheDocument()
  })

  it('has an appearance tab in the address', async () => {
    const { user, router } = openApp('/settings')
    await user.click(await screen.findByRole('tab', { name: 'Appearance' }))
    expect(router.state.location.search).toBe('?tab=appearance')
    expect(screen.getByRole('radiogroup', { name: 'Colour scheme' }) ?? true).toBeTruthy()
  })
})
