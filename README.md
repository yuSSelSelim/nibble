# nibble

**Your coding agents finally know about each other.**

A status bar for Claude Code, Codex CLI and Antigravity CLI (`agy`), with a small creature that acts out what the agent is doing. The bars in your different terminals talk to each other: they warn you when two agents edit the same file, and they hand work over when one of them runs low on quota.

![nibble demo](docs/demo.gif)

One Python file. No dependencies, no network access, no tokens spent.

## Install

Needs macOS, Linux or Windows, and Python 3.9+. Codex needs version 0.179 or newer.

```bash
curl -fsSLO https://raw.githubusercontent.com/yuSSelSelim/nibble/main/nibble.py
python3 nibble.py demo      # watch it first, changes nothing
python3 nibble.py install   # wires up every CLI it finds
```

On Windows use `python` in place of `python3`, and `curl.exe` in place of `curl`.

Restart your CLIs. The installer tells you if `~/.local/bin` is missing from your PATH, which the short `nibble` command needs. `nibble uninstall` restores the status line you had before.

## What it shows

- Model, effort, the tool running right now, the last skill used, repo and branch
- Every running subagent with its model, tokens and current tool, including `codex exec` and `agy -p` runs the agent started itself (macOS and Linux). Codex saves nothing with `--ephemeral`, so those runs show model and time but no tokens
- Context used, and in roughly how many steps it will be full
- Tokens in and out, cache hit rate, cost
- Usage limits, and when you will hit them at the current pace
- What your other CLIs are doing

What each CLI makes available differs, so some fields are missing in some of them.

## When agents collide

Two sessions that edit the same file within 15 minutes both get a warning:

```
⚠ same file: ball.ts ← codex
```

It sees edits made with the CLIs' own editing tools. A file changed by a shell command such as `sed` goes unnoticed.

Agents in separate worktrees of one repo cannot overwrite each other, but their branches can still conflict later. If both change the same file, the bar says so early:

```
⚠ will meet in a merge: ball.ts ← codex
```

The bar warns you. To tell the agents too:

```bash
nibble warn on      # nibble warn off removes it
```

After an edit, Claude Code and Codex then get a short note if another session changed that file in the last 15 minutes and is still open, or changed it since their own last edit:

```
nibble: you are not the only agent on this file. a codex session that is still open edited /app/ball.ts 9s ago. ...
```

It never blocks an edit, and each change is reported once. It is off by default because a note costs the agent about 80 tokens. It works in `claude -p` and `codex exec` too. In Codex, open `/hooks` once and trust it. `agy` cannot receive the note, but its edits are reported to the others while its bar is running.

## Hand work over

```bash
nibble pass codex         # copies a handover to your clipboard
nibble pass codex --run   # opens Codex with it
```

Works between `claude`, `codex` and `agy`. The handover has your requests, the plan, the files edited, git status, the last command that failed and where the agent stopped. It is built from local logs and git, so no model writes it and it costs nothing to make. It stays under about 3,500 tokens.

Common API key and password formats are hidden, but no filter is perfect. Use `--print` to read a handover before you share it. Inside Claude Code, run `! nibble pass codex`.

### Two Claude Code accounts

If you keep a work and a personal account in [separate config folders](https://code.claude.com/docs/en/authentication), give the second one a name:

```bash
nibble account work ~/.claude-work
nibble pass work --run
```

You switch by running the command; Nibble never switches by itself and never reads or stores a login. Each account stays subject to Anthropic's terms.

## Meet Nibble

![poses](docs/poses.png)

It reads, searches, types, runs, asks for your approval, celebrates, and falls asleep when you leave. Each running subagent adds a little one beside it, up to three.

## Good to know

- `agy` redraws its status line only when something changes, so Nibble holds its last pose there.
- Codex shows at most three rows, so Nibble peeks over the edge.
- `nibble pass` can hand over an `agy` session only if the bar was running in it.
- Below 76 columns only the numbers are shown.
- On Windows, `nibble pass codex --run` gives Codex the path of the handover file, not its text, so Codex may ask to read it.
- Turkish: `nibble install --lang tr`

Everything stays in `~/.nibble`. If the bar shows an error, attach `~/.nibble/error.log` to an issue.

## Tests

```bash
python3 -m unittest
```

## License

MIT
