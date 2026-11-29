import type { Meta, StoryObj } from '@storybook/react-vite'
import { filesEmpty, filesError, filesLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Browse',
  render: () => <AppAt route="/" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** Every file, the sensitive ones covered with their reason and a Show button. */
export const Ready: Story = {}
/** A link already filtered (a score range, most sensitive first). */
export const Filtered: Story = { render: () => <AppAt route="/?sort=sensitive&score=0.5-1" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(filesLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(filesEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(filesError) }
/** The lightbox on a picture, with its facts and identical copies beside it. Opened by the address (?view=). */
export const LightboxOpen: Story = { render: () => <AppAt route="/?view=1" /> }
export const Phone: Story = { tags: ['visual-phone'] }
