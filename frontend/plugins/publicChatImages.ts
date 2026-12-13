import { lstatSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
// The operator supplies a directory of reviewed public JPEG derivatives. It is
// bundled into this visitor build, never served as a directory or read on request.
export function publicImages(directory?: string): Record<string, string> {
  const images: Record<string, string> = {};
  if (!directory) return images;
  let total = 0;
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    if (!entry.isFile() || !/^[a-z0-9][a-z0-9-]{0,79}\.jpg$/.test(entry.name)) {
      throw new Error('Expected a named public JPEG');
    }
    const path = join(directory, entry.name);
    total += lstatSync(path).size;
    if (total > 2 * 1024 * 1024) throw new Error('Public Web Chat image budget exceeded');
    const data = readFileSync(path);
    if (data[0] !== 255 || data[1] !== 216 || data[2] !== 255) throw new Error('Invalid public JPEG');
    images['/web-chat-media/' + entry.name] = 'data:image/jpeg;base64,' + data.toString('base64');
  }
  return images;
}
