import { existsSync } from 'node:fs';
import type { E2EConfig } from 'e2e';
import { web } from '@e2e-dev/web';

const envFile = new URL('.env.e2e.local', import.meta.url);
if (existsSync(envFile)) process.loadEnvFile(envFile);

const username = process.env.BASAR_TEST_EMAIL;
const password = process.env.BASAR_TEST_PASSWORD;

export default {
  targets: [{ engine: web(), app: { url: process.env.APP_URL ?? 'http://localhost:3001' } }],
  // e2e rejects blank credentials at startup, which would also stop its MCP server.
  ...(username && password ? { credentials: { tester: { username, password } } } : {}),
} satisfies E2EConfig;
