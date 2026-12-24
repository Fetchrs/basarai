import type { FailureCount } from '@/types'

export function AdminFailuresTable({ failures }: { failures: FailureCount[] }) {
  if (failures.length === 0) {
    return (
      <div className="rounded-lg border bg-card py-8 text-center">
        <p className="text-[13px] text-muted-foreground">No failures</p>
      </div>
    )
  }

  return (
    <div className="overflow-x-auto rounded-lg border bg-card">
      <table className="w-full text-[14px]">
        <thead className="bg-surface-sunken text-left text-micro font-semibold uppercase tracking-[0.09em] text-muted-foreground">
          <tr>
            <th className="px-4 py-3">Error code</th>
            <th className="px-4 py-3 text-right">Images</th>
            <th className="px-4 py-3 text-right">Videos</th>
          </tr>
        </thead>
        <tbody>
          {failures.map((failure) => (
            <tr key={failure.error_code} className="border-t border-border-subtle hover:bg-accent">
              <td className="px-4 py-3 font-mono text-[13px]">{failure.error_code}</td>
              <td className="px-4 py-3 text-right tabular-nums">{failure.images}</td>
              <td className="px-4 py-3 text-right tabular-nums">{failure.videos}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
