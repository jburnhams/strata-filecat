import type { Meta, StoryObj } from '@storybook/react-vite'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/System',
  render: () => <AppAt route="/system" />,
  // Not screenshotted: the panel prints how long the server has been up, which changes with the clock.
  tags: ['no-visual'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
