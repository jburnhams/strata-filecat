import type { Meta, StoryObj } from '@storybook/react-vite'
import { settingsRefused } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Settings',
  render: () => <AppAt route="/settings" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const General: Story = {}
export const Appearance: Story = { render: () => <AppAt route="/settings?tab=appearance" /> }
/** Saving is refused; press Save settings to see the server's reason. */
export const SavingRefused: Story = { beforeEach: ({ msw }) => msw.use(settingsRefused), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
