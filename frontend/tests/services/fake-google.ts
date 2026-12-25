import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { once } from 'node:events'
import { createServer, type IncomingMessage } from 'node:http'
import type { AddressInfo } from 'node:net'
import { json } from 'node:stream/consumers'
import { promisify } from 'node:util'

/** The only key the fake accepts. The real Google would refuse it. */
export const FAKE_GEMINI_KEY = 'e2e-fake-gemini-key'

export interface Answer {
  status: number
  body: unknown
}

type Part = { text?: string }
type ImageRequest = { contents: { parts: Part[] }[] }
type VideoRequest = { input: string | Part[] }

const refuse = (status: number, code: string, message: string): Answer => ({
  status,
  body: { error: { code, message } },
})

const textOf = (parts: Part[]) => parts.map((part) => part.text ?? '').join('')

/** One frame, or one second, of ffmpeg's test picture. */
export async function testMedia(size: string, output: string[]): Promise<string> {
  const { stdout } = await promisify(execFile)(
    'ffmpeg',
    ['-v', 'error', '-f', 'lavfi', '-i', `testsrc=size=${size}:rate=10:duration=1`, ...output, 'pipe:1'],
    { encoding: 'buffer', maxBuffer: 50_000_000 },
  )
  return stdout.toString('base64')
}

/** A server on this machine that gives `answer` to each request, or `failed` when that throws. */
export async function serveAnswers(
  answer: (request: IncomingMessage) => Promise<Answer>,
  failed: (error: unknown) => Answer,
) {
  const server = createServer(async (request, response) => {
    const { status, body } = await answer(request).catch(failed)
    response.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(body))
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')

  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    async stop() {
      server.close()
      server.closeAllConnections()
      await once(server, 'close')
    },
  }
}

/** Answers the Google calls Basar makes: checking a key, making an image, making a video. */
export async function startFakeGoogle() {
  const image = await testMedia('1024x1024', ['-frames:v', '1', '-f', 'image2pipe', '-c:v', 'png'])
  // VP9, because the Chromium that runs the tests may not play H.264.
  const video = await testMedia('720x1280', [
    '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuv420p', '-f', 'mp4', '-movflags', 'frag_keyframe+empty_moov',
  ])
  const prompts: string[] = []
  const videoReads = new Map<string, number>()

  async function answer(request: IncomingMessage): Promise<Answer> {
    if (request.headers['x-goog-api-key'] !== FAKE_GEMINI_KEY) {
      return refuse(400, 'invalid_argument', 'API key not valid.')
    }
    const path = new URL(request.url ?? '/', 'http://fake').pathname.replace(/^\/v1(beta)?/, '')
    const route = `${request.method} ${path}`

    if (route === 'GET /models') return { status: 200, body: { models: [] } }

    if (/^POST \/models\/[^/]+:generateContent$/.test(route)) {
      const { contents } = (await json(request)) as ImageRequest
      prompts.push(textOf(contents.flatMap((content) => content.parts)))
      const parts = [{ inlineData: { mimeType: 'image/png', data: image } }]
      return { status: 200, body: { responseId: randomUUID(), candidates: [{ content: { role: 'model', parts } }] } }
    }

    if (route === 'POST /interactions') {
      const { input } = (await json(request)) as VideoRequest
      prompts.push(typeof input === 'string' ? input : textOf(input))
      const id = `int_${randomUUID()}`
      videoReads.set(id, 0)
      return { status: 200, body: { id, status: 'in_progress' } }
    }

    const id = /^GET \/interactions\/([^/]+)$/.exec(route)?.[1]
    const reads = id === undefined ? undefined : videoReads.get(id)
    if (id !== undefined && reads !== undefined) {
      videoReads.set(id, reads + 1)
      // Still running at the first read, so Basar has to come back for the video.
      if (reads === 0) return { status: 200, body: { id, status: 'in_progress' } }
      const steps = [{ type: 'model_output', content: [{ type: 'video', mime_type: 'video/mp4', data: video }] }]
      return { status: 200, body: { id, status: 'completed', steps } }
    }

    return refuse(404, 'not_found', `The fake Google has no answer for ${route}`)
  }

  const server = await serveAnswers(answer, (error) => refuse(500, 'internal', String(error)))
  return {
    ...server,
    /** Every prompt that asked for an image or a video. */
    prompts: () => [...prompts],
  }
}
