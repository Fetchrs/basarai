import type { IncomingMessage } from 'node:http'
import { json } from 'node:stream/consumers'
import { serveAnswers, testMedia, type Answer } from './fake-google'

/** The only keys the fake accepts. The real OpenRouter would refuse them. */
export const FAKE_OPENROUTER_KEY = 'e2e-fake-openrouter-key'
/** A key OpenRouter accepts, for an account with no credits left. */
export const FAKE_OPENROUTER_KEY_WITHOUT_CREDITS = 'e2e-fake-openrouter-key-without-credits'

interface ImageRequest {
  model: string
  prompt: string
  aspect_ratio: string
}

const refuse = (code: number, message: string, metadata?: object): Answer => ({
  status: code,
  body: { error: { code, message, metadata } },
})

const SIZES = { '1:1': '2048x2048', '16:9': '2560x1440', '9:16': '1440x2560' }

/** Answers the OpenRouter calls Basar makes: checking a key and making an image. */
export async function startFakeOpenRouter() {
  const images = new Map(
    await Promise.all(
      Object.entries(SIZES).map(async ([ratio, size]) => {
        const image = await testMedia(size, ['-frames:v', '1', '-f', 'image2pipe', '-c:v', 'png'])
        return [ratio, image] as const
      }),
    ),
  )
  const prompts: string[] = []

  async function answer(request: IncomingMessage): Promise<Answer> {
    const key = request.headers.authorization?.replace(/^Bearer /, '')
    if (key !== FAKE_OPENROUTER_KEY && key !== FAKE_OPENROUTER_KEY_WITHOUT_CREDITS) {
      return refuse(401, 'User not found.')
    }
    const route = `${request.method} ${request.url}`

    // As at the real one, this says nothing about the account's credits.
    if (route === 'GET /api/v1/key') return { status: 200, body: { data: { limit_remaining: null } } }

    if (route === 'POST /api/v1/images') {
      if (key === FAKE_OPENROUTER_KEY_WITHOUT_CREDITS) {
        return refuse(402, 'Insufficient credits. Add more using https://openrouter.ai/credits', {
          limit_source: 'openrouter_credits',
        })
      }
      const { model, prompt, aspect_ratio } = (await json(request)) as ImageRequest
      const image = images.get(aspect_ratio)
      if (model !== 'bytedance-seed/seedream-5-5') return refuse(404, `No model ${model}`)
      if (!image) return refuse(400, `The fake OpenRouter has no picture for ${aspect_ratio}`)
      prompts.push(prompt)
      return { status: 200, body: { data: [{ b64_json: image, media_type: 'image/png' }] } }
    }

    return refuse(404, `The fake OpenRouter has no answer for ${route}`)
  }

  const server = await serveAnswers(answer, (error) => refuse(500, String(error)))
  return {
    ...server,
    /** Every prompt that asked for an image. */
    prompts: () => [...prompts],
  }
}
