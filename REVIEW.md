# Reviewing Basar

Terms such as Brand, Generation and Provider Key are defined in `GLOSSARY.md`.

## Stops a merge

- **Exposed data.** A User or Agent can read or change another User's data. A Provider Key reaches a response, a log, the browser or an Agent.
- **Unexpected cost.** A Generation is sent to the Provider twice, or without a User or Agent asking for it, or past the limit of 3 in progress.
- **Lost Generations.** A Generation gets stuck, is marked failed after it succeeded, or loses its image or video.
- **A broken main flow.** A User can't sign in, open or edit a Brand, save a Provider Key, make a Generation or see it in History. The same goes for an Agent using the MCP tools.
- **An unsafe migration.** It loses or breaks existing data, or breaks the version still running: migrations are applied before the new image is deployed.
- **Risky code without a test.** The PR changes who can access what, Provider Keys, what gets billed or Generation state, and no test would fail if that change broke.
- **A test that proves nothing.** A test the PR adds or changes still passes when the behavior it covers is broken. Name the break it would miss.

## Becomes a ticket

Any other real problem the PR causes or makes worse is non-blocking. That includes layout bugs, an unmet acceptance criterion, a missing browser recording, misleading docs, and duplication or structure that makes the code harder to change.

Whoever handles the review opens a GitHub issue for each one, labeled `needs-triage`, with a link to the review comment. The PR doesn't wait for it.

## Don't report

- Style, naming and formatting, or anything `make lint` catches.
- Problems that were there before the PR and that it doesn't make worse.
- Problems that need rare timing or unusual input, unless they expose data, cost money, or lose or block a Generation.
