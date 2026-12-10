import { request as send, type IncomingHttpHeaders, type OutgoingHttpHeaders } from 'node:http';
import type { Connect } from 'vite';

const hopByHop = new Set([
  'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
  'te', 'trailer', 'transfer-encoding', 'upgrade', 'proxy-connection',
]);

function forwardedHeaders(headers: IncomingHttpHeaders, stripForwarded = false): OutgoingHttpHeaders {
  const nominated = new Set((headers.connection ?? '').split(',').map(value => value.trim().toLowerCase()));
  return Object.fromEntries(Object.entries(headers).filter(([name]) =>
    !hopByHop.has(name) && !nominated.has(name) &&
    !(stripForwarded && (name === 'forwarded' || name.startsWith('x-forwarded-')))
  ));
}

export const localProxy: Connect.NextHandleFunction = (request, response, next) => {
  const hosts = request.headersDistinct.host;
  if (hosts?.length !== 1 || hosts[0] !== '127.0.0.1:5173') {
    response.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
    response.end('عنوان المضيف غير مسموح.');
    return;
  }
  const path = request.url ?? '';
  if (!/^\/api(?:\/|\?|$)/.test(path)) return next();

  const headers = forwardedHeaders(request.headers, true);
  headers.host = '127.0.0.1:8000';
  const upstream = send({ hostname: '127.0.0.1', port: 8000, method: request.method, path, headers }, result => {
    response.writeHead(result.statusCode ?? 502, forwardedHeaders(result.headers));
    result.on('error', () => {
      console.warn('taskflow_proxy_response_failed');
      response.destroy();
    });
    result.pipe(response);
  });
  if (request.headersDistinct.origin) upstream.setHeader('Origin', request.headersDistinct.origin);
  upstream.setTimeout(15000, () => upstream.destroy());
  upstream.on('error', () => {
    if (response.destroyed) return;
    console.warn('taskflow_proxy_upstream_unavailable');
    if (response.headersSent) response.destroy();
    else {
      response.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8' });
      response.end('الخدمة المحلية غير متاحة.');
    }
  });
  response.on('close', () => { if (!response.writableFinished) upstream.destroy(); });
  request.on('error', () => { response.destroy(); upstream.destroy(); });
  request.pipe(upstream);
};
