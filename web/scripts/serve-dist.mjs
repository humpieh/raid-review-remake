// Serves the production build the way a host would, for trying the installed app on this PC:
// the service worker and the manifest only work outside `ng serve`.
//   node scripts/serve-dist.mjs [folder] [port]     (defaults: dist/raid-review-web/browser, 8080)
import { createReadStream, existsSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, normalize, resolve } from 'node:path';

const root = resolve(process.argv[2] ?? 'dist/raid-review-web/browser');
const port = Number(process.argv[3] ?? 8080);

const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.webmanifest': 'application/manifest+json',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.svg': 'image/svg+xml',
};

createServer((request, response) => {
  const pathname = new URL(request.url ?? '/', 'http://localhost').pathname;
  const asked = join(root, normalize(decodeURIComponent(pathname)));
  // Anything that isn't a file inside the build folder opens the app itself (single-page app).
  const inside = asked === root || asked.startsWith(root);
  const file = inside && existsSync(asked) && statSync(asked).isFile() ? asked : join(root, 'index.html');
  response.setHeader('Content-Type', TYPES[extname(file)] ?? 'application/octet-stream');
  response.setHeader('Cache-Control', 'no-cache');
  createReadStream(file).pipe(response);
}).listen(port, '127.0.0.1', () => {
  console.log(`Raid Review (built) is served on http://127.0.0.1:${port} from ${root}`);
});
