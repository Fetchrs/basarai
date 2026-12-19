// The MCP server is served by this same deployment (Next forwards /mcp to the backend).
export function mcpServerUrl(origin: string): string {
  return new URL('/mcp', origin).toString()
}

const SERVER_NAME = 'basar'

export function agentCommands(serverUrl: string) {
  return {
    claudeCode: `claude mcp add --transport http ${SERVER_NAME} ${serverUrl}`,
    codexAdd: `codex mcp add ${SERVER_NAME} --url ${serverUrl}`,
    codexLogin: `codex mcp login ${SERVER_NAME}`,
  }
}
