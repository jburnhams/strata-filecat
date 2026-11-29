// Sample data for the mock server (handlers.ts): invented names and numbers, shaped like the real API's answers.
import type { Collection, FileItem, Settings, SystemStatus } from '../api'

export const defaultSettings: Settings = {
  sensitive_model: 'nsfw-model',
  sensitive_threshold: 0.5,
  thumb_cache: '/home/ada/.cache/filecat/thumbs',
}

export const collections: Collection[] = [
  { name: 'phone-backup', profile: 'plain', note: null, roots: ['main'], files: 9, bytes: 41_300_000, scored: 8 },
  { name: 'chat-export', profile: 'export', note: 'Pictures from a chat app', roots: ['media'], files: 3, bytes: 2_100_000, scored: 3 },
]

let n = 0
/** The signed links the server gives a file item (the mock server answers any signature, see handlers.ts). */
export function links(f: Pick<FileItem, 'id' | 'kind' | 'blurred'>) {
  const at = (size: string, blur: boolean) => `/api/thumbs/sig/${Math.floor(f.id / 1000)}/${f.id}-${size}-${blur ? 'b' : 'r'}.jpg`
  if (f.kind === 'other') return { thumb: null, preview: null, thumb_revealed: null, preview_revealed: null }
  return {
    thumb: at('small', f.blurred),
    preview: at('large', f.blurred),
    thumb_revealed: f.blurred ? at('small', false) : null,
    preview_revealed: f.blurred ? at('large', false) : null,
  }
}

function file(over: Partial<FileItem> & Pick<FileItem, 'name' | 'collection'>): FileItem {
  n += 1
  const f: Omit<FileItem, 'thumb' | 'preview' | 'thumb_revealed' | 'preview_revealed'> = {
    id: n,
    root: over.collection === 'chat-export' ? 'media' : 'main',
    path: `${over.name}`,
    size: 2_400_000 + n * 91_000,
    sha256: n.toString(16).padStart(64, 'a'),
    mtime: 1_700_000_000 + n * 86_400,
    kind: 'image',
    sensitive: 0.04,
    blurred: false,
    frames: null,
    phash: (0x9a3c5f1e22b47d80n + BigInt(n)).toString(16).padStart(16, '0'),
    width: 4032,
    height: 3024,
    ...over,
  }
  return { ...f, ...links(f) }
}

/** The catalogue as the server holds it, in the order the files were found. */
export const initialFiles: FileItem[] = [
  file({ name: 'IMG_0101.jpg', collection: 'phone-backup', sensitive: 0.02 }),
  file({ name: 'IMG_0102.jpg', collection: 'phone-backup', sensitive: 0.91, blurred: true }),
  file({ name: 'IMG_0103.jpg', collection: 'phone-backup', sensitive: 0.07 }),
  file({ name: 'IMG_0104.heic', collection: 'phone-backup', sensitive: 0.55, blurred: true }),
  file({ name: 'Holiday.mp4', collection: 'phone-backup', kind: 'video', sensitive: 0.12, frames: 5, width: 1920, height: 1080 }),
  file({ name: 'IMG_0106.jpg', collection: 'phone-backup', sensitive: null, phash: null, sha256: null }),
  file({
    name: 'notes.txt',
    collection: 'phone-backup',
    kind: 'other',
    sensitive: null,
    phash: null,
    width: null,
    height: null,
    size: 1_400,
  }),
  file({ name: 'IMG_0108.png', collection: 'phone-backup', sensitive: 0.03, width: 1170, height: 2532 }),
  file({ name: 'IMG_0109.jpg', collection: 'phone-backup', sensitive: 0.06 }),
  file({ name: 'WA0001.jpg', collection: 'chat-export', sensitive: 0.02 }),
  file({ name: 'WA0002.jpg', collection: 'chat-export', sensitive: 0.97, blurred: true }),
  file({ name: 'IMG_0101.jpg', collection: 'chat-export', sensitive: 0.02, sha256: '1'.padStart(64, 'a') }),
  file({ name: 'IMG_0109 copy.jpg', collection: 'phone-backup', sensitive: 0.06, sha256: '9'.padStart(64, 'a'), size: 2_700_000 }),
  file({ name: 'WA0003.jpg', collection: 'chat-export', sensitive: 0.06, sha256: '9'.padStart(64, 'a'), size: 2_700_000 }),
]

/** Many files, to page through: `count` pictures, every seventh sensitive. */
export function manyFiles(count: number): FileItem[] {
  return Array.from({ length: count }, (_, i) =>
    file({
      name: `IMG_${String(1000 + i)}.jpg`,
      collection: 'phone-backup',
      id: 1000 + i,
      sensitive: i % 7 === 3 ? 0.9 : 0.03,
      blurred: i % 7 === 3,
    }),
  )
}

/** The server's answer: started a fixed 26 hours before the read, so the uptime shown is steady. */
export const systemStatus = (): SystemStatus => ({
  version: '0.1.0',
  commit: '3f9c2a41b8d0aa11',
  python: '3.13.2',
  platform: 'Linux-6.12-x86_64',
  started_at: new Date(Date.now() - 26 * 3600_000).toISOString(),
  folders: [
    { name: 'home', path: '/home/ada/.filecat', exists: true, total_bytes: 512_000_000_000, free_bytes: 210_000_000_000 },
    {
      name: 'thumbnails',
      path: '/home/ada/.cache/filecat/thumbs',
      exists: true,
      total_bytes: 512_000_000_000,
      free_bytes: 210_000_000_000,
    },
  ],
  services: [],
})
