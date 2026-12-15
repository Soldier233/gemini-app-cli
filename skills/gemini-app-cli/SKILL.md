---
name: gemini-app-cli
description: Use when the user wants to send a prompt to the Gemini desktop app on this Mac and read its answer — especially for task-mode (任务模式) agent work, or when they want a folder handed to Gemini as a working directory. Drives the real app through macOS Accessibility, so no API key or extra login is involved.
whenToUse: The user asks you to ask/consult Gemini, run something in Gemini, use the Gemini app, or hand Gemini a project folder.
metadata:
  tool: gcli
  platform: macOS
---

# Driving the Gemini desktop app

`gcli` sends a message to the running **Gemini.app** and prints the reply. It does not call
Google's API — it writes into the app's composer through macOS Accessibility and reads the
answer back from the transcript, so it uses the user's own account, models, MCP tools and
task mode.

It lives in this repository's `./gcli` (add that directory to `PATH`, or use the absolute path).
`gcli --help` lists everything.

## Before anything else

Accessibility permission is required for the app that runs `gcli`:

```bash
./gcli doctor        # must print: accessibility permission: True
```

If it is false, run `./gcli doctor --request`, then enable the hosting app under
*System Settings → Privacy & Security → Accessibility*. Do not try to work around this with
screenshots, `osascript`, or keystroke tools: they fail the same way.

`gcli` needs Gemini.app installed at `/Applications/Gemini.app` and running; it launches it if
needed.

## Ask something

```bash
./gcli ask "用一句话解释量子纠缠"           # new conversation, keeps the last used mode
./gcli ask --mode task "把 docs/ 整理成索引"  # 任务模式: Gemini may use tools and MCP servers
./gcli ask --mode ask  "写一个快排"           # 对话模式: plain question and answer
./gcli ask --current "继续"                  # append to the conversation open in the app
./gcli ask --stream "讲讲 TCP 拥塞控制"       # print tokens as they arrive
./gcli ask --json "列出三个 Python Web 框架"  # {answer, conversation, mode, model, folder, seconds}
./gcli ask --auto-approve --mode task "用 run_shell 执行 ls"  # auto-click "Always allow" on permission cards
./gcli "直接给一句话"                        # same as `gcli ask`
```

A bare `gcli <text>` is an ask. The answer is printed on stdout; progress notes go to stderr
with `--verbose`.

## Tool permission cards

The first time a task uses a tool (local MCP, shell, python...), Gemini inserts an inline card
「要允许 Gemini 使用“…”吗？」 with 不允许 / 允许一次 / 始终允许. While it waits the turn stops at
「正在等待输入」 and `gcli` will not answer it. Pass `--auto-approve` to `ask` or `wait` to
click 始终允许 (English: Always allow) automatically; the approval is account/device-level, so the
same tool does not ask again. The flag only presses a button when both the allow and allow-once
choices of a card are present.

## Give it a folder

Task mode can work inside a directory the user grants. The composer's 文件夹 button holds
that permission, and macOS asks the user once per folder.

```bash
./gcli folders                                  # what the app can attach right now
./gcli ask --folder ~/Documents/report "把里面的 docx 合并"
```

`--folder` first resolves the folder from Gemini's own menu (favorites plus recently used
folders) and otherwise opens the system picker. A folder that macOS has never granted may
need to be picked once by hand in the app; after that it shows up in `gcli folders` and works
from the command line.

## Inspect and steer the app

```bash
./gcli status          # pid, permission, window, mode, model, turn count, generating
./gcli read            # current conversation text
./gcli read -n 2       # last two messages
./gcli chats -n 20     # sidebar conversations
./gcli open "标题"      # switch to a conversation
./gcli new             # start a new conversation
./gcli mode task|ask   # only effective in a fresh, empty conversation
./gcli wait            # block until the current turn finishes
```

## Constraints worth knowing

- **One window, one conversation.** The app is single-window; `gcli` acts on whatever is open.
- **Mode is fixed per conversation.** The 对话/任务 buttons only exist before the first message;
  `--mode` therefore implies a new conversation.
- **Never interrupt real work.** If the app is still generating, `ask` refuses instead of
  hijacking the turn; use `./gcli wait` first, and `--force` only when the user explicitly
  wants to abandon that answer.
- **Long tasks.** `--timeout` defaults to 600s; `0` waits forever. Task mode can run for
  minutes, so prefer a generous timeout over retrying.
- **The answer includes task-mode progress text.** Task-mode rows carry the model's short
  status line before the actual answer; keep that in mind when quoting it back.
- **Cost and side effects are the user's.** Anything sent this way runs on the user's account
  and can touch their files when a folder is attached; do not send background noise.

## Debugging

```bash
./gcli doctor --tree --depth 8   # accessibility tree of the Gemini window
python3 tools/axdump.py --role AXButton
```

Elements are addressed by `AXIdentifier` (`send_button`, `stop_button`, `tab_stop_model_selector`,
`chat-input-mode-ask`, `chat-input-mode-assign`) and by the app's localized labels, so a UI
change upstream shows up as a missing element rather than a wrong click.
