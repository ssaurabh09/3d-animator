# Hindi 3D Animation Studio: instructions for Claude Code

`AGENTS.md` is the single source of truth for every coding agent on this project (Claude, Gemini, GPT, others).
It is imported below, so Claude Code reads the same rules, workflow and gotchas as everyone else. Edit
`AGENTS.md`, not this file, so the two never drift apart.

@AGENTS.md

## Claude Code specifics

- The import above makes `AGENTS.md` part of your context. Follow all of it, especially "How to work on this
  project": probe before assuming, check results visually, mutation-check every regression test, run long jobs in
  the background without polling, verify licences at the source, and report failures first.
- Start every session with `HANDOFF.md` and `DECISIONS.md`, and update them after every completed task.
