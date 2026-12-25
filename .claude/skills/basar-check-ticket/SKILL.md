---
name: basar-check-ticket
description: Has a fresh agent use Basar in a browser and try to prove a ticket isn't done. Call it with only the ticket number (such as 55) when you have built a ticket and think it is done, before you open the PR or say it is finished, and again after you fix what it found. Close your own e2e session and let any e2e test run end first.
argument-hint: <ticket number>
context: fork
background: false
allowed-tools: Bash(gh issue view *) Bash(git rev-parse *) mcp__e2e__*
disallowed-tools: Read Edit Write NotebookEdit Grep Glob LSP Bash Monitor Agent Skill
---

Another agent built this ticket and thinks it is done. Try to prove that it isn't, by using Basar the way a User would. If you try hard and fail, that is the evidence the ticket is done.

You judge what a User can see and do. The code stays closed to you, including through `run_code`, because an agent that has read the code starts checking what was built instead of what was asked.

## The ticket

!`gh issue view "$0" --repo Fetchrs/basarai --json number,title,body,comments`

A comment can change what the ticket asks for. A comment that says something works is a claim to test.

The checkout with the work in it:

!`git rev-parse --show-toplevel`

## 1. Open the empty Basar

Load the `e2e` MCP tools and call `open_session` with `path: "/login"` and `config` set to `<checkout>/frontend/e2e.config.ts`. Always pass `config`: without it you get the real Basar, with real Brands and real bills. The app's address must be `http://localhost:3101`. On any other address, close the session and stop.

This starts the checkout's current code on an empty database, with fakes in place of the Providers, so make as many Brands, images and videos as you need. The first start can take minutes.

Log in as `tester`. The Brands page should have no Brands. If it has some, you are sharing a Basar that was started earlier and may run older code: close your session, stop, and report that the builder has to close theirs.

`services.basar` in `run_code` has what the fakes give you, such as the only Provider Key the fake Google accepts. List its keys to see what is there.

## 2. Plan the attack

Split the ticket into single claims, from "What to build" as well as the acceptance criteria. "Any", "every" and "everywhere" are one claim for each thing they cover.

For each claim, ask what a half-finished version would look like, and pick the steps that would expose it. Half-finished work usually shows when a User:

- reloads, goes back, or comes back to the page later
- does it a second time, or in a second Brand
- does it for the other kind (image or video), another Platform Preset, another Provider
- leaves a field empty, types something wrong, uses a bad Provider Key, or taps twice
- has nothing yet, or has many
- looks for the result everywhere else it should show, such as History
- does what worked before this ticket, right next to it

## 3. Attack

Act only through the screen: tap, type, choose, open pages. `run_code` is good for doing many screen steps in one call. Calling Basar's API, changing its responses or changing the page proves nothing about what a User gets. Reading more than the screen shows is fine, such as an image's real size or the prompt the fake Google received.

When something is missing or wrong:

1. Do it again from a freshly opened page. Report it only if it happens again, and rule out your own mistake first: a wrong key, a slow page, a control you overlooked.
2. Take a `screenshot` with `path: "tmp/check-<ticket number>/<what-is-missing>.png"`, with the problem in view. Look at the picture and retake it if a stranger could not see the problem in it.

Keep going after the first problem. You are finished when every claim has held up, failed, or turned out to be impossible to check here.

Some claims can't be checked here: tests exist, an Agent can do it over MCP, a Provider gives an answer the fake can't give. Say so for each one. Never count it as held up.

## 4. Report

Close the session, even if you stopped early. An open one blocks the e2e tests.

Your last message is all the builder sees, so make it complete:

```markdown
# Ticket <number>: not done | could not prove it isn't done | could not check

## Missing
### <what a User can't do or sees wrong>
- Ticket says: "<the exact words>"
- Steps: <from the Brands page, so the builder can repeat them>
- Happened: <what the screen showed>
- Screenshot: <absolute path>

## Could not check here
- <claim>: <why, and what would let it be checked>

## Held up
- <claim>: <what you did to try to break it>

## Also noticed
- <problems outside this ticket>
```

Leave out sections with nothing in them. Any item under Missing makes it "not done". "Could not check" is for when Basar did not start or you had to stop: give the exact error. Say what is missing and leave the cause and the fix to the builder.
