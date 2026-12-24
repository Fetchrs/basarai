import { headers } from 'next/headers'
import { notFound, redirect } from 'next/navigation'
import { auth } from '@clerk/nextjs/server'
import { GeneratePage } from '@/components/generation/generate-page'
import type { StartImage } from '@/lib/start-image'
import type { Brand, GenerationDetail, VideoLengthChoice } from '@/types'

async function getServerApiUrl(path: string) {
  const serverBase = process.env.NEXT_SERVER_API_URL || process.env.NEXT_PUBLIC_API_URL
  if (!serverBase) throw new Error('API base URL is not configured')
  if (serverBase.startsWith('http://') || serverBase.startsWith('https://')) {
    const base = new URL(serverBase)
    const basePathname = base.pathname.replace(/\/+$/, '')
    const nextPathname = path.replace(/^\/+/, '')
    base.pathname = [basePathname, nextPathname].filter(Boolean).join('/') || '/'
    return base.toString()
  }
  const requestHeaders = await headers()
  const host = requestHeaders.get('x-forwarded-host') || requestHeaders.get('host')
  const protocol = requestHeaders.get('x-forwarded-proto') || 'http'
  if (!host) throw new Error('Request host is unavailable for server-side API call')
  const normalizedBase = serverBase.replace(/\/+$/, '')
  const normalizedPath = path.replace(/^\/+/, '')
  return new URL(`${normalizedBase}/${normalizedPath}`, `${protocol}://${host}`).toString()
}

async function fetchFromApi(path: string): Promise<Response> {
  const { userId, getToken } = await auth()
  if (!userId) redirect('/login')
  const token = await getToken()
  if (!token) redirect('/login')

  const response = await fetch(await getServerApiUrl(path), {
    headers: { Authorization: `Bearer ${token}` },
    cache: 'no-store',
  })
  if (response.status === 401) redirect('/login')
  return response
}

async function loadBrand(brandId: string): Promise<Brand> {
  const response = await fetchFromApi(`/brands/${brandId}`)
  if (response.status === 404) notFound()
  if (!response.ok) throw new Error('Failed to load brand')

  const payload: unknown = await response.json()
  if (
    !payload ||
    typeof payload !== 'object' ||
    typeof (payload as Record<string, unknown>).name !== 'string' ||
    !('logo_url' in (payload as Record<string, unknown>))
  ) {
    throw new Error('Invalid brand payload')
  }
  return payload as Brand
}

/** The lengths a video can have, each with its Cost Estimate. */
async function loadVideoLengths(): Promise<VideoLengthChoice[]> {
  const response = await fetchFromApi('/generation-options')
  if (!response.ok) throw new Error('Failed to load the video lengths')
  return (await response.json()).video_lengths
}

/** The image an address asks to start a video from, or null if it can't be a Start Image. */
async function loadStartImage(brandId: string, imageId: string): Promise<StartImage | null> {
  const response = await fetchFromApi(
    `/brands/${brandId}/generations/${encodeURIComponent(imageId)}`,
  )
  // Deleted since, or not an id at all.
  if (response.status === 404 || response.status === 422) return null
  if (!response.ok) throw new Error('Failed to load the Start Image')

  const image = (await response.json()) as GenerationDetail
  if (image.kind !== 'image' || image.status !== 'succeeded') return null
  const { id, image_url, width, height, prompt } = image
  return { id, image_url, width, height, prompt_excerpt: prompt }
}

export default async function BrandGeneratorPage({
  params,
  searchParams,
}: {
  params: { brandId: string }
  searchParams: { start_image?: string | string[] }
}) {
  const { brandId } = params
  const imageId = searchParams.start_image
  const [brand, videoLengths, startImage] = await Promise.all([
    loadBrand(brandId),
    loadVideoLengths(),
    typeof imageId === 'string' && imageId ? loadStartImage(brandId, imageId) : null,
  ])
  return (
    <GeneratePage
      // Another Start Image, or none, begins a new page: the address alone decides.
      key={startImage?.id ?? 'none'}
      brandId={brandId}
      brandName={brand.name}
      brandHasLogo={Boolean(brand.logo_url)}
      videoLengths={videoLengths}
      startImage={startImage}
    />
  )
}
