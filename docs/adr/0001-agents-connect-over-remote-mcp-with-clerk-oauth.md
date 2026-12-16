# Agents connect over a remote MCP server inside FastAPI, signed in with Clerk OAuth

Users want their own Agents (Claude, Codex) to work on their Brands. We serve one remote MCP endpoint at `/mcp`, mounted inside the existing FastAPI backend, and Agents sign in through Clerk acting as the OAuth server with dynamic client registration. Remote plus OAuth is the only combination that works in Claude.ai and Claude Desktop connectors as well as Claude Code and Codex, and keeping the server in FastAPI lets MCP tools call the same service code as the web routes instead of re-implementing ownership checks.

## Considered Options

- **Local stdio package (`npx`/`uvx`) calling a public API**: rejected; it does not work in Claude.ai connectors and puts a versioned client on every user's machine.
- **Personal access tokens minted in Basar settings**: rejected for v1; Claude.ai connectors cannot use static tokens, and it would need its own token storage and revocation UI. May return later for scripts and CI.
- **MCP server in the Next.js layer (Clerk's `@clerk/mcp-tools`)**: rejected; all business logic lives in the Python backend, so a TypeScript server would only proxy it and add a second place to enforce Brand ownership.

## Consequences

- The scope is deliberately narrower than the web app. Provider Keys never pass through an Agent, because the raw key would land in the Agent's transcript. Brand deletion and Logo upload also stay web-only.
- Generations run as background tasks so a tool call can return a Generation id within any client's timeout; this changes the web app's generation flow too.
- Each User may have at most 3 Generations in progress at once, so a looping Agent cannot run up the User's own Provider bill.
