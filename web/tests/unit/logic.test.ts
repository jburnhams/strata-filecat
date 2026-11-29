import { describe, expect, it } from 'vite-plus/test'
import { filesQuery, thumbUrl } from '../../src/api'
import { initialFiles, links } from '../../src/mocks/fixtures'
import { parseScore } from '../../src/screens/BrowseScreen'

describe('score range in the URL', () => {
  it('reads a pair, and nothing else', () => {
    expect(parseScore('0.5-1')).toEqual([0.5, 1])
    expect(parseScore('0-0.25')).toEqual([0, 0.25])
    for (const bad of [null, '', '1-0.5', '0.5', 'a-b', '0.5-2', '-1-0.5']) expect(parseScore(bad)).toBeNull()
  })
})

describe('the query a set of filters makes', () => {
  it('leaves out what is not filtered', () => {
    expect(filesQuery({ collection: '', kind: 'all', q: '', score: null, sort: 'id' })).toEqual({
      collection: null,
      q: null,
      kind: null,
      min_sensitive: null,
      max_sensitive: null,
      sort: 'id',
    })
  })
  it('sends each filter that is set', () => {
    expect(filesQuery({ collection: 'a', kind: 'video', q: 'x', score: [0.5, 1], sort: 'sensitive' })).toEqual({
      collection: 'a',
      q: 'x',
      kind: 'video',
      min_sensitive: 0.5,
      max_sensitive: 1,
      sort: 'sensitive',
    })
  })
})

describe('thumbnail addresses', () => {
  const base = initialFiles[0]!
  const sensitive = { ...base, id: 7, blurred: true, ...links({ id: 7, kind: 'image', blurred: true }) }
  const plain = { ...base, id: 8, blurred: false, ...links({ id: 8, kind: 'image', blurred: false }) }
  it('use the clear link only when a blurred picture is revealed', () => {
    expect(thumbUrl(sensitive, 'small', false)).toMatch(/\/api\/thumbs\/sig\/0\/7-small-b\.jpg$/)
    expect(thumbUrl(sensitive, 'large', true)).toMatch(/\/7-large-r\.jpg$/)
    expect(thumbUrl(plain, 'small', true)).toMatch(/\/8-small-r\.jpg$/)
  })
  it('give no address for a file with no picture', () => {
    expect(thumbUrl({ ...base, kind: 'other', ...links({ id: 9, kind: 'other', blurred: false }) }, 'small', false)).toBeNull()
  })
})
