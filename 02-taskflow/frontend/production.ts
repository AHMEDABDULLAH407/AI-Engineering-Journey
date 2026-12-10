import { createServer, type IncomingMessage } from 'node:http';
import { readFile, readdir } from 'node:fs/promises';
import { gzipSync } from 'node:zlib';
import { localProxy } from './localProxy.ts';

const root = new URL('./dist/', import.meta.url);
const mime: Record<string, string> = {
  html: 'text/html; charset=utf-8', js: 'text/javascript; charset=utf-8',
  css: 'text/css; charset=utf-8', woff2: 'font/woff2',
};
const policy = "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'";

function acceptsGzip(request: IncomingMessage) {
  return request.headers['accept-encoding']?.split(',').some(value => {
    const [encoding, ...parameters] = value.trim().toLowerCase().split(';');
    return encoding === 'gzip' && !parameters.some(parameter => /^\s*q\s*=\s*0(?:\.0*)?\s*$/.test(parameter));
  });
}

async function start() {
  const files = new Map<string, { content: Buffer; compressed?: Buffer; type: string }>();
  const entries = await readdir(new URL('assets/', root), { withFileTypes: true });
  for (const name of ['index.html', 'appearance.js', ...entries.filter(entry =>
    entry.isFile() && /^[\w.-]+\.(?:js|css|woff2)$/.test(entry.name)
  ).map(entry => 'assets/' + entry.name)]) {
    const type = mime[name.split('.').at(-1)!];
    const content = await readFile(new URL(name, root));
    files.set('/' + name, { content, type, compressed: type.startsWith('text/') ? gzipSync(content) : undefined });
  }

  const server = createServer({ requestTimeout: 15000, headersTimeout: 10000 }, (request, response) => {
    response.setHeader('Content-Security-Policy', policy);
    response.setHeader('X-Content-Type-Options', 'nosniff');
    response.setHeader('X-Frame-Options', 'DENY');
    response.setHeader('Referrer-Policy', 'no-referrer');
    response.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
    response.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
    response.setHeader('Cache-Control', 'no-store');
    localProxy(request, response, () => {
      if (request.method !== 'GET' && request.method !== 'HEAD') {
        response.writeHead(405, { Allow: 'GET, HEAD' }).end();
        return;
      }
      const path = (request.url ?? '').split('?')[0];
      const file = files.get(path === '/' ? '/index.html' : path);
      if (!file) { response.writeHead(404).end(); return; }
      const compressed = file.compressed && acceptsGzip(request);
      const bytes = compressed ? file.compressed! : file.content;
      response.setHeader('Content-Type', file.type);
      response.setHeader('Content-Length', bytes.length);
      if (file.compressed) response.setHeader('Vary', 'Accept-Encoding');
      if (compressed) response.setHeader('Content-Encoding', 'gzip');
      response.writeHead(200).end(request.method === 'HEAD' ? undefined : bytes);
    });
  });
  server.on('error', () => { console.error('taskflow_web_listener_failed'); process.exitCode = 1; });
  server.listen(5173, '127.0.0.1', () => console.info('TaskFlow Web http://127.0.0.1:5173'));
}

start().catch(() => { console.error('taskflow_web_build_unavailable'); process.exitCode = 1; });
