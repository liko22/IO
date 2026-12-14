@AGENTS.md

# Claude Code specifics

The rules above (AGENTS.md) are canonical and shared with other agents. Edit them there, not here.
This file only adds notes for Claude Code.

- **Start of session:** read [TODO.md](TODO.md) (the Decisions table and the current task). Then
  follow AGENTS.md §5 exactly.
- **Planning:** use plan mode for tasks that touch more than 3 files or a security-relevant module
  (`auth/`, `storage/`, `crypto/`, Electron `main`/`preload`).
- **Reference repo:** to learn from `C:\Users\niko1\Desktop\io-projekt2` without flooding the
  context, delegate the reading to an Explore subagent and ask for a summary. Never edit there.
- **Long processes** (`pnpm dev`, the engine server, model downloads): run them in the background
  and wait for completion notifications. Don't poll in a loop.
- **Verification:** for UI tasks, build the app and run the relevant Playwright spec. Mention
  anything you could not observe yourself (QR scan on a phone, audio quality by ear) in the final
  report as `needs human`.
- **Reporting:** end each task with what changed (with file links), how it was verified (commands
  plus results), and what is left or deferred.
