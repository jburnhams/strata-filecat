import { describe, expect, it } from 'vite-plus/test'
import { filesQuery, thumbUrl } from '../../src/api'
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
  it('ask for the real picture only when it is revealed', () => {
    expect(thumbUrl(7, 'small', false)).toMatch(/\/api\/files\/7\/thumb\?size=small$/)
    expect(thumbUrl(7, 'large', true)).toMatch(/size=large&reveal=true$/)
  })
})
