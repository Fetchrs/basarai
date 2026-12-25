import { existsSync } from 'node:fs';
import { defineConfig } from 'e2e';
import { web } from '@e2e-dev/web';
import { APP_PORT, localBasar } from './tests/services/local-basar';

const envFile = new URL('.env.e2e.local', import.meta.url);
if (existsSync(envFile)) process.loadEnvFile(envFile);

const username = process.env.BASAR_TEST_EMAIL;
const password = process.env.BASAR_TEST_PASSWORD;

// e2e rejects blank credentials at startup, which would also stop its MCP server.
export const credentials = username && password ? { tester: { username, password } } : undefined;

// The tests, on a Basar of their own: an empty local database and fake Providers.
export default defineConfig({
  services: { basar: localBasar },
  targets: [
    {
      engine: web(),
      app: {
        url: `http://localhost:${APP_PORT}`,
        command: {
          executable: 'node',
          args: ['node_modules/next/dist/bin/next', 'dev', '--port', String(APP_PORT)],
          // These win over .env.local, which only adds the Clerk keys.
          env: ({ services }) => ({
            NEXT_PUBLIC_SUPABASE_URL: services.basar.supabaseUrl,
            NEXT_PUBLIC_API_URL: '/api',
            NEXT_SERVER_API_URL: services.basar.backendUrl,
            BACKEND_ORIGIN: services.basar.backendUrl,
            NEXT_DIST_DIR: '.e2e/next',
            NEXT_TELEMETRY_DISABLED: '1',
          }),
          startupTimeout: 120_000,
          log: '.e2e/logs/frontend.log',
        },
      },
    },
  ],
  // `next dev` compiles each page when a test first opens it.
  assertionTimeout: 30_000,
  credentials,
});
