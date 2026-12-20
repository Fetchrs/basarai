'use client'
// PROTOTYPE (throwaway): floating bar to flip variants (←/→) and scenarios.

import { useEffect } from 'react'
import { usePathname, useRouter, useSearchParams } from 'next/navigation'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { SCENARIOS, type Scenario } from './shared'

export function PrototypeSwitcher({
  variants, names, current, scenario,
}: { variants: string[]; names: Record<string, string>; current: string; scenario?: Scenario }) {
  const router = useRouter()
  const pathname = usePathname()
  const params = useSearchParams()

  function go(next: { variant?: string; state?: string }) {
    const q = new URLSearchParams(params.toString())
    if (next.variant) q.set('variant', next.variant)
    if (next.state) q.set('state', next.state)
    router.replace(`${pathname}?${q.toString()}`)
  }
  function step(d: number) {
    const i = variants.indexOf(current)
    go({ variant: variants[(i + d + variants.length) % variants.length] })
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const t = e.target as HTMLElement
      if (t.closest('input, textarea, select, [contenteditable="true"]')) return
      if (e.key === 'ArrowLeft') step(-1)
      if (e.key === 'ArrowRight') step(1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (process.env.NODE_ENV === 'production') return null
  return (
    <div className="fixed bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-full bg-slate-900 px-3 py-2 text-[13px] text-white shadow-2xl">
      <button type="button" onClick={() => step(-1)} aria-label="Previous variant"><ChevronLeft className="h-4 w-4" /></button>
      <span className="min-w-[180px] text-center font-medium">{current} ({names[current]})</span>
      <button type="button" onClick={() => step(1)} aria-label="Next variant"><ChevronRight className="h-4 w-4" /></button>
      {scenario && <span className="mx-1 h-4 w-px bg-white/30" />}
      {scenario && <select
        value={scenario}
        onChange={(e) => go({ state: e.target.value })}
        className="rounded-full bg-slate-800 px-2 py-1 text-[12px]"
        aria-label="Scenario"
      >
        {SCENARIOS.map((s) => <option key={s} value={s}>{s}</option>)}
      </select>}
    </div>
  )
}
