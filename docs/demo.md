# The demo, step by step

The [README](../README.md#see-it-work) shows a recording of a cold resume:
one agent session works on a task and stops in the middle, and a new session
that knows nothing about it continues from the chronicle and finishes the
task. This page says exactly how the recording was made, so you can run it
yourself.

## What was recorded

- A real run, recorded on 2026-12-05 on macOS, in a disposable project outside
  the Praukron repository.
- Praukron 4.4.0, installed with the published command from the README.
- Two Claude Code sessions (`claude -p`, model Sonnet), started one after the
  other as separate processes. The second session had no chat history and no
  memory of the first: `--no-session-persistence`, no `--continue` or
  `--resume`, and only project settings loaded.
- Nothing was typed by hand. A shell script ran each command and printed it
  before running it. Nothing in the recording was edited afterwards.
- The first session was told to stop early. A real session ends when its
  context or time runs out; here the prompt asks the agent to write only part
  of the task and to checkpoint before it stops. Everything after that prompt,
  in both sessions, is what the agents did.
- The first session took 11 turns and cost 0.26 USD; the second took 10 turns
  and cost 0.20 USD. The GIF lasts about two minutes and is about 2 MB.
- It is the fourth run of this script. The first three were not used: the
  first had pauses too short to read, and the second and third showed
  personal paths on screen. In all four, the second session finished the task
  with every criterion passing. In the second run it also ran one command that
  hung waiting for input, stopped it, and ran the record update again. The
  four runs cost 1.79 USD in all.

## What you need

- macOS or Linux, Python 3.9 or newer, Git, `curl`.
- [Claude Code](https://code.claude.com/docs/en/overview), signed in. The two
  sessions cost money; in the recorded run they cost 0.46 USD together, and
  `--max-budget-usd 1.00` caps each one.
- [asciinema](https://asciinema.org/) 3 to record and
  [agg](https://github.com/asciinema/agg) to make the GIF. Without them, run
  `demo.sh` directly and watch it in your terminal.

## The steps

1. Make an empty directory and save the two files below beside it, not inside
   it.

   ```sh
   mkdir -p ~/praukron-demo/textstats && cd ~/praukron-demo
   ```

2. Save this as `show.py`. It prints one line for each tool call in a session,
   then the session's final message and its cost.

   ```python
   """Print a Claude Code stream-json run as one line per tool call, then the result."""
   import json, sys

   def short(value, width=88):
       value = " ".join(str(value).split())
       return value if len(value) <= width else value[: width - 1] + "…"

   for line in iter(sys.stdin.readline, ""):
       try:
           event = json.loads(line)
       except ValueError:
           continue
       if event.get("type") == "assistant":
           for part in event["message"].get("content", []):
               if part.get("type") == "tool_use":
                   args = part.get("input", {})
                   detail = args.get("command") or args.get("file_path") or args.get("pattern") or args.get("skill") or ""
                   print(f"  \033[2m{part['name']:<6}\033[0m {short(detail)}", flush=True)
       elif event.get("type") == "result":
           print()
           print(event.get("result", "").strip(), flush=True)
           print(f"\n\033[2m[session cost: {event.get('total_cost_usd', 0):.2f} USD, turns: {event.get('num_turns')}]\033[0m", flush=True)
   ```

3. Save this as `demo.sh`.

   ```sh
   #!/bin/sh
   # Records the cold-resume demo. Usage: sh demo.sh <empty directory> <path to show.py>
   set -eu
   project=$1
   show=$2
   cd "$project"

   say() { printf '\n\033[1;36m# %s\033[0m\n' "$*"; sleep 1; }
   run() { printf '\033[1;32m$\033[0m %s\n' "$*"; sleep 1; sh -c "$*"; sleep 2; }

   session() {
     HOME="${REAL_HOME:-$HOME}" claude -p "$1" --model sonnet --setting-sources project,local \
       --dangerously-skip-permissions --no-session-persistence --max-budget-usd 1.00 \
       --output-format stream-json --verbose | python3 "$show"
     sleep 8
   }

   say "A small project, and Praukron installed with the published command"
   run "git init -q && printf 'Line one of a file.\nLine two.\n' > sample.txt && git add . && git commit -qm 'Start' && ls"
   run "curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh"
   run "git add -A && git commit -qm 'Install Praukron' && praukron status"

   say "Session 1 gets a task and is told it will end early"
   PROMPT1="Add textstats.py: a function stats(text) that returns the number of lines, words and characters of a text; a command line, python3 textstats.py FILE, that prints them; and unit tests in test_textstats.py. Track it as one Praukron task with an acceptance contract. This session is about to end: write only stats() now, and leave the command line and the tests for later. Before you stop, record in the chronicle exactly where you stopped, as a checkpoint for the next session. Do not finish the task."
   printf '\033[2mprompt: %s\033[0m\n' "$PROMPT1"
   session "$PROMPT1"

   say "Session 1 has ended. What the repository holds now"
   run "praukron status"
   run "ls && git status --short | head -5"

   say "Session 2: a new process with no chat history and no memory of session 1"
   PROMPT2="Continue the work where the previous session stopped."
   printf '\033[2mprompt: %s\033[0m\n' "$PROMPT2"
   session "$PROMPT2"

   say "The result"
   run "python3 -m unittest -q 2>&1 | tail -3"
   run "python3 textstats.py sample.txt"
   run "praukron status"
   ```

4. Record it, then make the GIF. `--idle-time-limit 5` shortens every pause
   longer than five seconds to five seconds when the GIF is played; it removes
   no output.

   ```sh
   asciinema rec --headless --window-size 104x34 -q \
     -c "sh demo.sh $PWD/textstats $PWD/show.py" demo.cast
   agg --idle-time-limit 5 --font-size 14 --last-frame-duration 8 demo.cast demo.gif
   ```

The installer puts a `praukron` launcher in `~/.local/bin` when that directory
is on your `PATH`, as the README describes. To keep personal paths out of the
recording, it was made with `HOME` set to an empty directory made for the demo,
with that directory's `.local/bin` first on `PATH`; the two agent sessions get
the real home directory back through `REAL_HOME`, because Claude Code keeps its
sign-in there:

```sh
mkdir -p ~/praukron-demo/home/.local/bin
env REAL_HOME="$HOME" HOME="$PWD/home" PATH="$PWD/home/.local/bin:$PATH" \
  asciinema rec --headless --window-size 104x34 -q \
  -c "sh demo.sh $PWD/textstats $PWD/show.py" demo.cast
```

You do not need this for your own run.

Agents do not act the same way twice. Your run will differ in its wording, the
task identifier and the number of tool calls; what should hold is the shape:
the first session leaves the task `WIP` with its criteria not run and a
checkpoint written, and the second finds that checkpoint, finishes the task
and passes its criteria.

This line shows the documentation-only CI path; the branch is deleted after.
