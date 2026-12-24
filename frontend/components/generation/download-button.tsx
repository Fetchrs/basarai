'use client'

import { useState } from 'react'
import { Download } from 'lucide-react'
import { downloadFile } from '@/lib/download'
import { Button } from '@/components/ui/button'

interface DownloadButtonProps {
  fileUrl: string | null
  downloadFilename: string | null
  label?: string
  disabled?: boolean
}

export function DownloadButton({
  fileUrl,
  downloadFilename,
  label = 'Download',
  disabled: forceDisabled = false,
}: DownloadButtonProps) {
  const [downloading, setDownloading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const disabled = forceDisabled || !fileUrl || !downloadFilename

  async function handleDownload() {
    if (disabled || !fileUrl || !downloadFilename) return
    setDownloading(true)
    setError(null)
    try {
      await downloadFile(fileUrl, downloadFilename)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed. Please try again.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <div className="flex flex-col items-start gap-1">
      <Button
        type="button"
        onClick={handleDownload}
        disabled={disabled || downloading}
      >
        <Download className="h-4 w-4" />
        {downloading ? 'Downloading…' : label}
      </Button>
      {error && <p className="text-[12px] text-destructive">{error}</p>}
    </div>
  )
}
