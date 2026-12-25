import { costEstimateText, elapsedText } from '@/lib/video'
import { AdminStats, VideoSeconds } from '@/types'

interface AdminStatsCardsProps {
  stats: AdminStats
}

interface StatCardProps {
  label: string
  value: number | string
  note?: string
}

function StatCard({ label, value, note }: StatCardProps) {
  return (
    <div className="rounded-lg border border-border px-4 py-[15px]">
      <p className="text-[12px] text-[#475569]">{label}</p>
      <p className="mt-1 text-[25px] font-semibold tabular-nums">{value}</p>
      {note && <p className="mt-1 text-[12px] text-[#475569]">{note}</p>}
    </div>
  )
}

function VideoTimeCard({ seconds }: { seconds: VideoSeconds | null }) {
  const label = 'Median video time, last 30 days'
  if (!seconds) return <StatCard label={label} value="No videos" />
  return (
    <StatCard
      label={label}
      value={elapsedText(Math.round(seconds.median))}
      note={`90th percentile ${elapsedText(Math.round(seconds.p90))} (min:sec)`}
    />
  )
}

export function AdminStatsCards({ stats }: AdminStatsCardsProps) {
  return (
    <div className="grid gap-3">
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <StatCard label="Accounts" value={stats.total_accounts} />
        <StatCard label="Brands" value={stats.total_brands} />
        <StatCard label="Generations" value={stats.total_generations} />
        <StatCard label="Images" value={stats.generations_by_kind.image} />
        <StatCard label="Videos" value={stats.generations_by_kind.video} />
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Pending" value={stats.generations_by_status.pending} />
        <StatCard label="Processing" value={stats.generations_by_status.processing} />
        <StatCard label="Succeeded" value={stats.generations_by_status.succeeded} />
        <StatCard label="Failed" value={stats.generations_by_status.failed} />
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard label="OpenAI generations" value={stats.generations_by_provider.openai} />
        <StatCard label="Gemini generations" value={stats.generations_by_provider.gemini} />
        <StatCard label="OpenRouter generations" value={stats.generations_by_provider.openrouter} />
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Last 7 days" value={stats.generations_last_7d} />
        <StatCard label="Last 30 days" value={stats.generations_last_30d} />
        <StatCard label="Completed brand kits" value={stats.brand_kits_complete} />
        <StatCard label="Active provider keys" value={stats.active_provider_keys} />
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <StatCard
          label="Video spend, last 30 days"
          value={costEstimateText(stats.video_spend_last_30d_usd)}
          note="Estimate, on Users' own Gemini bills"
        />
        <VideoTimeCard seconds={stats.video_seconds_last_30d} />
        <StatCard
          label="Gemini keys without video access"
          value={stats.gemini_keys_without_video_access}
        />
      </div>
    </div>
  )
}
