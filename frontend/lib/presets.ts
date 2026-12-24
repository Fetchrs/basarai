import type { GenerationKind, ImagePreset, PlatformPreset, VideoPreset } from '@/types'

export interface PresetInfo {
  width: number
  height: number
  label: string
  shortLabel: string
}

export const PLATFORM_PRESETS: Record<PlatformPreset, PresetInfo> = {
  instagram_post:       { width: 1080, height: 1080, label: 'Instagram Post', shortLabel: 'Post' },
  instagram_story:      { width: 1080, height: 1920, label: 'Instagram Story', shortLabel: 'Story' },
  instagram_reel_cover: { width: 1080, height: 1920, label: 'Instagram Reel Cover', shortLabel: 'Reel' },
  facebook_post:        { width: 1200, height:  630, label: 'Facebook Post', shortLabel: 'Post' },
  facebook_cover:       { width:  820, height:  312, label: 'Facebook Cover', shortLabel: 'Cover' },
  facebook_story:       { width: 1080, height: 1920, label: 'Facebook Story', shortLabel: 'Story' },
  twitter_post:         { width: 1200, height:  675, label: 'Twitter Post', shortLabel: 'Post' },
  twitter_header:       { width: 1500, height:  500, label: 'Twitter Header', shortLabel: 'Header' },
  linkedin_post:        { width: 1200, height:  627, label: 'LinkedIn Post', shortLabel: 'Post' },
  linkedin_banner:      { width: 1584, height:  396, label: 'LinkedIn Banner', shortLabel: 'Banner' },
  tiktok_video_cover:   { width: 1080, height: 1920, label: 'TikTok Video Cover', shortLabel: 'Cover' },
  youtube_thumbnail:    { width: 1280, height:  720, label: 'YouTube Thumbnail', shortLabel: 'Thumb' },
  youtube_banner:       { width: 2560, height: 1440, label: 'YouTube Banner', shortLabel: 'Banner' },
  instagram_reel:        { width:  720, height: 1280, label: 'Instagram Reel', shortLabel: 'Reel' },
  instagram_story_video: { width:  720, height: 1280, label: 'Instagram Story', shortLabel: 'Story' },
  tiktok_video:          { width:  720, height: 1280, label: 'TikTok Video', shortLabel: 'TikTok' },
  youtube_short:         { width:  720, height: 1280, label: 'YouTube Short', shortLabel: 'Short' },
  facebook_story_video:  { width:  720, height: 1280, label: 'Facebook Story', shortLabel: 'Story' },
  youtube_video:         { width: 1280, height:  720, label: 'YouTube Video', shortLabel: 'YouTube' },
  facebook_video:        { width: 1280, height:  720, label: 'Facebook Video', shortLabel: 'Facebook' },
  linkedin_video:        { width: 1280, height:  720, label: 'LinkedIn Video', shortLabel: 'LinkedIn' },
  x_video:               { width: 1280, height:  720, label: 'X Video', shortLabel: 'X' },
}

export function gcd(a: number, b: number): number {
  return b === 0 ? a : gcd(b, a % b)
}

export function aspectRatioLabel(width: number, height: number): string {
  const g = gcd(width, height)
  return `${width / g}:${height / g}`
}

export const VIDEO_PRESET_ROWS: { label: string; presets: VideoPreset[] }[] = [
  {
    label: 'Vertical 9:16',
    presets: ['instagram_reel', 'instagram_story_video', 'tiktok_video', 'youtube_short', 'facebook_story_video'],
  },
  {
    label: 'Landscape 16:9',
    presets: ['youtube_video', 'facebook_video', 'linkedin_video', 'x_video'],
  },
]

/** The image presets, as the image form groups them. */
export const PRESETS_BY_PLATFORM: Record<string, ImagePreset[]> = {
  Instagram: ['instagram_post', 'instagram_story', 'instagram_reel_cover'],
  Facebook:  ['facebook_post', 'facebook_cover', 'facebook_story'],
  'Twitter/X': ['twitter_post', 'twitter_header'],
  LinkedIn:  ['linkedin_post', 'linkedin_banner'],
  TikTok:    ['tiktok_video_cover'],
  YouTube:   ['youtube_thumbnail', 'youtube_banner'],
}

export interface PresetFilterGroup {
  label: string
  options: { value: PlatformPreset; label: string }[]
}

const videoPresets = VIDEO_PRESET_ROWS.flatMap((row) => row.presets)
const presetLabels = (presets: PlatformPreset[]) => presets.map((id) => PLATFORM_PRESETS[id].label)
const videoLabels = new Set(presetLabels(videoPresets))
const imageLabels = new Set(presetLabels(Object.values(PRESETS_BY_PLATFORM).flat()))

function filterOptions(presets: PlatformPreset[], kind: GenerationKind) {
  return presets.map((value) => {
    const { label } = PLATFORM_PRESETS[value]
    // A closed list shows only the option, so a name both kinds use has to say which it is.
    const shared = imageLabels.has(label) && videoLabels.has(label)
    return { value, label: shared ? `${label} (${kind})` : label }
  })
}

/** Every preset, as the History filter lists them. */
export const PRESET_FILTER_GROUPS: PresetFilterGroup[] = [
  ...Object.entries(PRESETS_BY_PLATFORM).map(([platform, presets]) => ({
    label: `${platform} images`,
    options: filterOptions(presets, 'image'),
  })),
  { label: 'Videos', options: filterOptions(videoPresets, 'video') },
]
