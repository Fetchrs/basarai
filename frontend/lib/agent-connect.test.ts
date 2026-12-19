import { describe, expect, it } from 'vitest'
import { agentCommands, mcpServerUrl } from './agent-connect'

describe('mcpServerUrl', () => {
  it('puts /mcp on the deployment origin', () => {
    expect(mcpServerUrl('https://basar.example.com')).toBe('https://basar.example.com/mcp')
  })

  it('keeps the port of a local deployment', () => {
    expect(mcpServerUrl('http://localhost:3001')).toBe('http://localhost:3001/mcp')
  })

  it('does not double the slash when the origin ends with one', () => {
    expect(mcpServerUrl('https://basar.example.com/')).toBe('https://basar.example.com/mcp')
  })
})

describe('agentCommands', () => {
  it('adds Basar to Claude Code and Codex at the given server URL', () => {
    expect(agentCommands('https://basar.example.com/mcp')).toEqual({
      claudeCode: 'claude mcp add --transport http basar https://basar.example.com/mcp',
      codexAdd: 'codex mcp add basar --url https://basar.example.com/mcp',
      codexLogin: 'codex mcp login basar',
    })
  })
})
