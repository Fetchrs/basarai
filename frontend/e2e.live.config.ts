import type { E2EConfig } from 'e2e';
import { web } from '@e2e-dev/web';
import { credentials } from './e2e.config';

// The live browser (.mcp.json), on the Basar you started yourself and its real data.
export default {
  // Matches no file: the tests make videos, which would bill a real Brand. e2e rejects an empty list.
  tests: ['no-tests-on-the-real-app'],
  targets: [{ engine: web(), app: { url: process.env.APP_URL ?? 'http://localhost:3001' } }],
  credentials,
} satisfies E2EConfig;
