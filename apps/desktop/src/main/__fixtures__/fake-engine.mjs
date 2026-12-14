// Minimal stand-in for rw-engine used by engine.test.ts. Behaviour via FAKE_MODE:
//   ok (default)   - serve /health, print the ready line
//   exit-on-start  - exit(1) immediately
//   silent         - never print a ready line
import { createServer } from 'node:http';

const mode = process.env.FAKE_MODE ?? 'ok';
const token = process.env.RW_SESSION_TOKEN;
if (mode === 'exit-on-start') process.exit(1);

const server = createServer((req, res) => {
  const ok = req.url === '/health' && req.headers.authorization === `Bearer ${token}`;
  res.writeHead(ok ? 200 : 401, { 'content-type': 'application/json' });
  res.end(JSON.stringify(ok ? { status: 'ok', version: 'fake' } : { code: 'AUTH_TOKEN_INVALID' }));
});
server.listen(0, '127.0.0.1', () => {
  process.stdout.write('some unrelated log line\n');
  if (mode !== 'silent') {
    process.stdout.write(JSON.stringify({ port: server.address().port, pid: process.pid }) + '\n');
  }
});
