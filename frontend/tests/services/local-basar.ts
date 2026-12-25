import { execFile, spawn } from 'node:child_process'
import { once } from 'node:events'
import { cp, mkdir, open, readFile, rm, writeFile } from 'node:fs/promises'
import { connect, createServer, type AddressInfo } from 'node:net'
import { join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { parseEnv, promisify } from 'node:util'
import { defineService } from 'e2e'
import { FAKE_GEMINI_KEY, startFakeGoogle } from './fake-google'
import {
  FAKE_OPENROUTER_KEY,
  FAKE_OPENROUTER_KEY_WITHOUT_CREDITS,
  startFakeOpenRouter,
} from './fake-openrouter'

export const APP_PORT = 3101
const APP_ORIGIN = `http://localhost:${APP_PORT}`

const REPO = fileURLToPath(new URL('../../../', import.meta.url))
const SCRATCH = join(REPO, 'frontend/.e2e')
const SUPABASE_WORKDIR = join(SCRATCH, 'supabase-project')
const SUPABASE_PROJECT = 'basarai-e2e'
const UNUSED_SUPABASE_PARTS =
  'realtime,imgproxy,mailpit,postgres-meta,studio,edge-runtime,logflare,vector,supavisor'

async function supabase(...args: string[]): Promise<string> {
  // SUPABASE_* variables could name another project.
  const env = Object.fromEntries(
    Object.entries(process.env).filter(([name]) => !name.startsWith('SUPABASE_')),
  ) as NodeJS.ProcessEnv
  const { stdout } = await promisify(execFile)(
    'supabase',
    [...args, '--workdir', SUPABASE_WORKDIR],
    { env, maxBuffer: 50_000_000 },
  )
  return stdout
}

/** Deletes the test database, and only that: the project is the one in SUPABASE_WORKDIR. */
const deleteDatabase = () => supabase('stop', '--no-backup')

/** A new database with the repo's migrations, apart from the one `supabase start` gives the repo. */
async function startDatabase() {
  const config = (await readFile(join(REPO, 'supabase/config.toml'), 'utf8'))
    .replace(/^project_id = .*$/m, `project_id = "${SUPABASE_PROJECT}"`)
    .replace(/\b5432(\d)\b/g, '5632$1')
  if (!config.includes(`project_id = "${SUPABASE_PROJECT}"`)) {
    throw new Error('supabase/config.toml has no project_id to replace, so the test database would not be apart.')
  }
  await rm(SUPABASE_WORKDIR, { recursive: true, force: true })
  await mkdir(join(SUPABASE_WORKDIR, 'supabase'), { recursive: true })
  await writeFile(join(SUPABASE_WORKDIR, 'supabase/config.toml'), config)
  await cp(join(REPO, 'supabase/migrations'), join(SUPABASE_WORKDIR, 'supabase/migrations'), { recursive: true })

  await deleteDatabase()
  await supabase('start', '--exclude', UNUSED_SUPABASE_PARTS)
  const status = JSON.parse(await supabase('status', '--output', 'json'))
  const url: string = status.API_URL
  const secretKey: string = status.SECRET_KEY
  if (new URL(url).hostname !== '127.0.0.1' || !secretKey) {
    throw new Error(`Expected a Supabase on this machine with a secret key, got ${url}`)
  }
  return { url, secretKey }
}

/** Clerk's address for this instance, which its publishable key holds in base64. */
async function clerkIssuer(): Promise<string> {
  const env = parseEnv(await readFile(join(REPO, 'frontend/.env.local'), 'utf8'))
  const encodedHost = env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY?.split('_')[2]
  if (!encodedHost) throw new Error('frontend/.env.local has no NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY.')
  return `https://${Buffer.from(encodedHost, 'base64').toString().replace(/\$$/, '')}`
}

async function freePort(): Promise<number> {
  const server = createServer().listen(0, '127.0.0.1')
  await once(server, 'listening')
  const { port } = server.address() as AddressInfo
  server.close()
  await once(server, 'close')
  return port
}

async function isListening(port: number): Promise<boolean> {
  const socket = connect(port, 'localhost')
  try {
    await once(socket, 'connect')
    return true
  } catch {
    return false
  } finally {
    socket.destroy()
  }
}

async function startBackend(
  { database, googleUrl, openrouterUrl, signal }:
  {
    database: { url: string; secretKey: string }
    googleUrl: string
    openrouterUrl: string
    signal: AbortSignal
  },
) {
  const port = await freePort()
  const logPath = join(SCRATCH, 'logs/backend.log')
  await mkdir(join(SCRATCH, 'logs'), { recursive: true })
  const log = await open(logPath, 'w')
  const backend = spawn(
    'uv',
    [
      'run', '--no-project', '--python', '3.13',
      '--with-requirements', join(REPO, 'backend/requirements.txt'),
      'uvicorn', 'app.main:app', '--app-dir', join(REPO, 'backend'),
      '--host', '127.0.0.1', '--port', String(port),
    ],
    {
      // Not backend/, where the app would read .env and its real Supabase key.
      cwd: SCRATCH,
      stdio: ['ignore', log.fd, log.fd],
      env: {
        PATH: process.env.PATH,
        HOME: process.env.HOME,
        SUPABASE_URL: database.url,
        SUPABASE_SECRET_KEY: database.secretKey,
        GOOGLE_API_URL: googleUrl,
        OPENROUTER_API_URL: openrouterUrl,
        CLERK_ISSUER: await clerkIssuer(),
        CLERK_AUTHORIZED_PARTIES: APP_ORIGIN,
      } as unknown as NodeJS.ProcessEnv,
    },
  )
  const exited = once(backend, 'exit')
  exited.catch(() => {})
  await log.close()

  const url = `http://127.0.0.1:${port}`
  const stop = async () => {
    if (backend.exitCode === null && backend.kill()) await exited
  }
  try {
    while (!(await fetch(`${url}/health`).then((r) => r.ok, () => false))) {
      if (backend.exitCode !== null || backend.pid === undefined) {
        throw new Error(`The backend did not start; see ${logPath}`)
      }
      await sleep(250, undefined, { signal })
    }
  } catch (error) {
    await stop()
    throw error
  }
  return { url, stop }
}

/** Everything behind Basar's frontend: an empty database, fake Providers, and a backend on them. */
export const localBasar = defineService({
  // The first run downloads Supabase's images and the backend's packages.
  startupTimeout: 600_000,
  shutdownTimeout: 60_000,
  async *start({ signal }) {
    if (await isListening(APP_PORT)) {
      throw new Error(`Port ${APP_PORT} is taken. Another e2e run would lose its database; wait for it to end.`)
    }
    const google = await startFakeGoogle()
    const openrouter = await startFakeOpenRouter()
    try {
      const database = await startDatabase()
      const backend = await startBackend({
        database, googleUrl: google.url, openrouterUrl: openrouter.url, signal,
      })
      try {
        yield {
          supabaseUrl: database.url,
          backendUrl: backend.url,
          geminiKey: FAKE_GEMINI_KEY,
          googlePrompts: google.prompts,
          openrouterKey: FAKE_OPENROUTER_KEY,
          openrouterKeyWithoutCredits: FAKE_OPENROUTER_KEY_WITHOUT_CREDITS,
          openrouterPrompts: openrouter.prompts,
        }
      } finally {
        await backend.stop()
      }
    } finally {
      await google.stop()
      await openrouter.stop()
      await deleteDatabase()
    }
  },
})
