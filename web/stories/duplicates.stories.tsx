import type { Meta, StoryObj } from '@storybook/react-vite'
import { duplicatesEmpty, duplicatesError, duplicatesLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Duplicates',
  render: () => <AppAt route="/duplicates" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** Sets of identical files, the most wasteful first, with where each copy is. */
export const Ready: Story = {}
/** Only sets that span collections. */
export const AcrossCollections: Story = { render: () => <AppAt route="/duplicates?across=1" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(duplicatesLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(duplicatesEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(duplicatesError) }
export const Phone: Story = { tags: ['visual-phone'] }
