import type { Meta, StoryObj } from '@storybook/react-vite'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/System',
  render: () => <AppAt route="/system" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
