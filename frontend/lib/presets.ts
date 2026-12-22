import type { GenerationKind, ImagePreset, PlatformPreset } from '@/types'

export interface PresetInfo {
  kind: GenerationKind
  width: number
  height: number
  label: string
  shortLabel: string
}

export const PLATFORM_PRESETS: Record<PlatformPreset, PresetInfo> = {
  instagram_post:       { kind: 'image', width: 1080, height: 1080, label: 'Instagram Post', shortLabel: 'Post' },
  instagram_story:      { kind: 'image', width: 1080, height: 1920, label: 'Instagram Story', shortLabel: 'Story' },
  instagram_reel_cover: { kind: 'image', width: 1080, height: 1920, label: 'Instagram Reel Cover', shortLabel: 'Reel' },
  facebook_post:        { kind: 'image', width: 1200, height:  630, label: 'Facebook Post', shortLabel: 'Post' },
  facebook_cover:       { kind: 'image', width:  820, height:  312, label: 'Facebook Cover', shortLabel: 'Cover' },
  facebook_story:       { kind: 'image', width: 1080, height: 1920, label: 'Facebook Story', shortLabel: 'Story' },
  twitter_post:         { kind: 'image', width: 1200, height:  675, label: 'Twitter Post', shortLabel: 'Post' },
  twitter_header:       { kind: 'image', width: 1500, height:  500, label: 'Twitter Header', shortLabel: 'Header' },
  linkedin_post:        { kind: 'image', width: 1200, height:  627, label: 'LinkedIn Post', shortLabel: 'Post' },
  linkedin_banner:      { kind: 'image', width: 1584, height:  396, label: 'LinkedIn Banner', shortLabel: 'Banner' },
  tiktok_video_cover:   { kind: 'image', width: 1080, height: 1920, label: 'TikTok Video Cover', shortLabel: 'Cover' },
  youtube_thumbnail:    { kind: 'image', width: 1280, height:  720, label: 'YouTube Thumbnail', shortLabel: 'Thumb' },
  youtube_banner:       { kind: 'image', width: 2560, height: 1440, label: 'YouTube Banner', shortLabel: 'Banner' },
  instagram_reel:        { kind: 'video', width: 720, height: 1280, label: 'Instagram Reel', shortLabel: 'Reel' },
  instagram_story_video: { kind: 'video', width: 720, height: 1280, label: 'Instagram Story', shortLabel: 'Story' },
  tiktok_video:          { kind: 'video', width: 720, height: 1280, label: 'TikTok Video', shortLabel: 'Video' },
  youtube_short:         { kind: 'video', width: 720, height: 1280, label: 'YouTube Short', shortLabel: 'Short' },
  facebook_story_video:  { kind: 'video', width: 720, height: 1280, label: 'Facebook Story', shortLabel: 'Story' },
  youtube_video:         { kind: 'video', width: 1280, height: 720, label: 'YouTube Video', shortLabel: 'Video' },
  facebook_video:        { kind: 'video', width: 1280, height: 720, label: 'Facebook Video', shortLabel: 'Video' },
  linkedin_video:        { kind: 'video', width: 1280, height: 720, label: 'LinkedIn Video', shortLabel: 'Video' },
  x_video:               { kind: 'video', width: 1280, height: 720, label: 'X Video', shortLabel: 'Video' },
}

export function gcd(a: number, b: number): number {
  return b === 0 ? a : gcd(b, a % b)
}

export function aspectRatioLabel(width: number, height: number): string {
  const g = gcd(width, height)
  return `${width / g}:${height / g}`
}

// Image presets only: what the image form and the History filter offer.
export const PRESETS_BY_PLATFORM: Record<string, ImagePreset[]> = {
  Instagram: ['instagram_post', 'instagram_story', 'instagram_reel_cover'],
  Facebook:  ['facebook_post', 'facebook_cover', 'facebook_story'],
  'Twitter/X': ['twitter_post', 'twitter_header'],
  LinkedIn:  ['linkedin_post', 'linkedin_banner'],
  TikTok:    ['tiktok_video_cover'],
  YouTube:   ['youtube_thumbnail', 'youtube_banner'],
}
