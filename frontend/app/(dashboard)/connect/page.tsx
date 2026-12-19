'use client'

import { useEffect, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Notice } from '@/components/ui/notice'
import { agentCommands, mcpServerUrl } from '@/lib/agent-connect'

function CopyField({ value, label }: { value: string; label: string }) {
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), 2000)
    return () => clearTimeout(timer)
  }, [copied])

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(true)
    } catch {
      // Clipboard can be blocked; the text stays selectable.
    }
  }

  return (
    <div className="flex items-center gap-2">
      <code className="min-w-0 flex-1 select-all overflow-x-auto whitespace-nowrap rounded-md border bg-secondary px-3 py-2 font-mono text-[13px]">
        {value}
      </code>
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={handleCopy}
        disabled={!value}
        aria-label={`Copy ${label}`}
      >
        {copied ? <Check /> : <Copy />}
        {copied ? 'Copied' : 'Copy'}
      </Button>
    </div>
  )
}

export default function ConnectAgentPage() {
  const [serverUrl, setServerUrl] = useState('')

  useEffect(() => {
    setServerUrl(mcpServerUrl(window.location.origin))
  }, [])

  const commands = agentCommands(serverUrl)

  return (
    <div className="mx-auto max-w-[620px]">
      <h1 className="text-[30px] font-semibold leading-[1.16] tracking-tight">
        Connect your Agent
      </h1>
      <p className="mb-6 mt-2 text-muted-foreground">
        Add Basar to Claude or Codex. Your Agent can then work on your Brands for you.
      </p>

      <div className="space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="text-[16px]">Server URL</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <CopyField value={serverUrl} label="server URL" />
            <p className="text-[13px] text-muted-foreground">
              Your Agent asks you to sign in to Basar the first time. No key needed.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-[16px]">Claude</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-[14px]">
            <ol className="list-decimal space-y-1 pl-5">
              <li>In Claude, open Settings, then Connectors.</li>
              <li>Choose Add custom connector and paste the server URL.</li>
              <li>Select Connect and sign in to Basar.</li>
            </ol>
            <p className="text-muted-foreground">Using Claude Code? Run this:</p>
            <CopyField value={serverUrl && commands.claudeCode} label="Claude Code command" />
            <p className="text-muted-foreground">
              Then run <code className="font-mono">/mcp</code> in Claude Code to sign in.
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-[16px]">Codex</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-[14px]">
            <p className="text-muted-foreground">Add Basar:</p>
            <CopyField value={serverUrl && commands.codexAdd} label="Codex add command" />
            <p className="text-muted-foreground">Then sign in:</p>
            <CopyField value={commands.codexLogin} label="Codex sign-in command" />
          </CardContent>
        </Card>

        <Notice>
          Your Agent can work with Brands, Brand Kits and Generations. Provider Keys, Brand
          deletion and Logo upload stay in the web app.
        </Notice>
      </div>
    </div>
  )
}
