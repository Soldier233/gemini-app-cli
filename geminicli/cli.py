"""Command line interface for driving the Gemini macOS app."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import __version__, ax
from .gemini import GeminiApp, GeminiError, NoPermission, NotRunning

DEFAULT_TIMEOUT = 600.0
POLL = 0.5


class Console:
    def __init__(self, verbose: bool = False, quiet: bool = False):
        self.verbose = verbose
        self.quiet = quiet

    def note(self, msg: str):
        if self.verbose and not self.quiet:
            print(f"· {msg}", file=sys.stderr, flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gcli",
        description="Send prompts to the Gemini desktop app and read the replies.",
        epilog=(
            "Examples:\n"
            "  gcli ask \"用一句话解释量子纠缠\"\n"
            "  gcli ask --current \"继续刚才的任务\"\n"
            "  gcli ask --mode ask --stream \"写一个快排\"\n"
            "  gcli read\n"
            "  gcli status\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version=f"gcli {__version__}")

    sub = p.add_subparsers(dest="command")

    ask = sub.add_parser("ask", aliases=["send", "a"], help="send a prompt and print the reply")
    ask.add_argument("prompt", nargs="+", help="the message to send")
    ask.add_argument("-m", "--mode", choices=["task", "ask"], default=None,
                     help="composer mode: task (任务) or ask (对话); default: keep current")
    ask.add_argument("--new", action="store_true",
                     help="start a new conversation first (default when --current/--chat absent)")
    ask.add_argument("--current", action="store_true",
                     help="append to the conversation currently open in the app")
    ask.add_argument("--chat", metavar="TITLE", help="switch to an existing conversation by title")
    ask.add_argument("-t", "--timeout", type=float, default=DEFAULT_TIMEOUT,
                     help=f"seconds to wait for the reply (0 = forever, default {DEFAULT_TIMEOUT:g})")
    ask.add_argument("--stream", action="store_true", help="print the reply as it is generated")
    ask.add_argument("--json", action="store_true", help="emit a JSON object instead of plain text")
    ask.add_argument("-q", "--quiet", action="store_true", help="suppress progress output")
    ask.add_argument("-v", "--verbose", action="store_true", help="show progress on stderr")
    ask.add_argument("--no-wait", action="store_true",
                     help="send the message and return immediately")
    ask.add_argument("--activate", action="store_true",
                     help="bring the Gemini app to the front (not needed for normal use)")
    ask.add_argument("--force", action="store_true",
                     help="send even if Gemini is still answering the previous message")
    ask.add_argument("--auto-approve", action="store_true",
                     help="answer Gemini's inline permission cards with 'Always allow'")
    ask.add_argument("-f", "--folder", metavar="PATH",
                     help="attach this folder as the task working directory")

    folders = sub.add_parser("folders", aliases=["folder"],
                             help="list folders Gemini can attach to a task")
    folders.add_argument("--json", action="store_true")

    read = sub.add_parser("read", aliases=["show"], help="print the open conversation")
    read.add_argument("--json", action="store_true")
    read.add_argument("-n", "--last", type=int, default=0,
                      help="only print the last N populated messages")

    sub.add_parser("new", help="start a new conversation")

    st = sub.add_parser("status", help="show app state, mode and permission")
    st.add_argument("--json", action="store_true")

    mode = sub.add_parser("mode", help="select the composer mode (task / ask)")
    mode.add_argument("value", nargs="?", choices=["task", "ask"], help="mode to select")

    chats = sub.add_parser("chats", aliases=["list"], help="list sidebar conversations")
    chats.add_argument("-n", "--limit", type=int, default=20)
    chats.add_argument("--all", action="store_true")

    op = sub.add_parser("open", help="open a conversation by title")
    op.add_argument("title", nargs="+")

    wait = sub.add_parser("wait", help="wait for the current answer to finish")
    wait.add_argument("-t", "--timeout", type=float, default=DEFAULT_TIMEOUT)
    wait.add_argument("--json", action="store_true")
    wait.add_argument("--auto-approve", action="store_true",
                      help="answer Gemini's inline permission cards with 'Always allow'")

    doc = sub.add_parser("doctor", help="diagnose permissions and the AX tree")
    doc.add_argument("--request", action="store_true",
                     help="ask macOS to show the Accessibility permission prompt")
    doc.add_argument("--tree", action="store_true", help="print the accessibility tree")
    doc.add_argument("--depth", type=int, default=12, help="tree depth for --tree")

    sk = sub.add_parser("skill", help="install this tool as a DeepSeek Harness skill")
    sk.add_argument("action", nargs="?", choices=["install", "uninstall", "status"],
                    default="status")

    return p


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


def open_app(args) -> GeminiApp:
    return GeminiApp(timeout=2.0, autolaunch=True)


def format_status(app: GeminiApp) -> dict:
    return {
        "running": True,
        "pid": app.pid,
        "trusted": ax.is_trusted(),
        "window": app.window_title(),
        "mode": app.current_mode(),
        "model": app.model_name(),
        "turns": app.turn_count(),
        "generating": app.is_generating(),
    }


def stream_until_done(app: GeminiApp, console: Console, timeout: float,
                      stream: bool, *, conversation_id: str | None = None,
                      existing_ids=(), previous_text: str = "",
                      auto_approve: bool = False):
    """Poll the app until the answer stops changing. Returns (answer, title, seconds)."""
    start = time.time()
    printed = 0
    last_text = ""
    stable_since = None
    saw_generation = False
    switched = ("Lost the selected conversation while waiting. "
                "Reopen the original chat and run `gcli wait` to retrieve its reply.")

    while True:
        elapsed = time.time() - start
        if timeout and elapsed > timeout:
            if not stream and last_text:
                print(last_text, file=sys.stderr)
            raise TimeoutError(f"no finished reply after {timeout:g}s")

        # A new chat gets its sidebar entry asynchronously. Never sample the
        # transcript until it has an ID distinct from the pre-send chats.
        selected = app.selected_conversation_id()
        if not conversation_id:
            if not selected:
                if elapsed >= 10:
                    raise GeminiError("No selected chat. Show the sidebar and run `gcli wait`.")
                time.sleep(POLL)
                continue
            if selected in existing_ids:
                raise GeminiError(switched)
            conversation_id = selected
        elif selected != conversation_id:
            raise GeminiError(switched)
        generating = app.is_generating()
        text = app.answer_text()
        title = app.window_title()
        # The user can switch during an AX read, even before a streaming print.
        if app.selected_conversation_id() != conversation_id:
            raise GeminiError(switched)
        if auto_approve:
            pressed = app.approve_permission_card()
            if pressed:
                console.note(f"answered permission card: {pressed}")
                stable_since = None
                time.sleep(POLL)
                continue
        saw_generation = saw_generation or generating
        if previous_text and text == previous_text and (generating or not saw_generation):
            time.sleep(POLL)
            continue
        previous_text = ""

        if stream and text and len(text) > printed:
            sys.stdout.write(text[printed:])
            sys.stdout.flush()
            printed = len(text)

        if text != last_text:
            last_text = text
            stable_since = time.time()

        if not generating and text.strip():
            # require the text to settle briefly so late tokens are captured
            if stable_since and time.time() - stable_since >= 0.9:
                break
        time.sleep(POLL)

    if stream and printed < len(last_text):
        sys.stdout.write(last_text[printed:])
        sys.stdout.flush()
    return last_text, title, time.time() - start


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def cmd_ask(args) -> int:
    console = Console(args.verbose, args.quiet)
    prompt = " ".join(args.prompt).strip()
    if not prompt:
        print("error: empty prompt", file=sys.stderr)
        return 2

    app = open_app(args)
    if args.activate:
        from .gemini import activate
        activate()
        time.sleep(0.3)

    busy = app.is_generating()
    if busy and not args.force:
        raise GeminiError(
            "Gemini is still working on the previous message (possible task in "
            "progress). Wait for it with `gcli wait`, or pass --force to "
            "interrupt it."
        )
    if busy:
        console.note("Gemini is busy; proceeding because --force was given")

    # pick the conversation
    if args.chat:
        app.open_conversation(args.chat)
        time.sleep(1.0)
        console.note(f"opened conversation {app.window_title()!r}")
    elif not args.current:
        app.new_chat()
        time.sleep(1.2)
        console.note("started a new conversation")
    else:
        console.note(f"using open conversation {app.window_title()!r}")

    conversation_id = app.selected_conversation_id()
    if not (args.chat or args.current) and (conversation_id or app.rows()):
        raise GeminiError("could not verify a new conversation")
    if args.mode:
        try:
            selected = app.set_mode(args.mode)
        except GeminiError as exc:
            raise GeminiError(
                f"cannot switch mode here ({exc}); the mode is fixed once a "
                "conversation has started. Drop --current/--chat to start a new "
                "conversation in that mode."
            ) from exc
        console.note(f"mode: {selected}")
    mode = app.current_mode()

    folder = None
    if args.folder:
        folder = app.attach_folder(args.folder)
        console.note(f"folder {args.folder} ({folder})")

    start_title = app.window_title()
    model = app.model_name()
    if args.json and not folder:
        folder = (app.attached_folders() or [None])[0]
    existing_ids = set()
    previous_text = ""
    if not args.no_wait:
        if conversation_id:
            previous_text = app.answer_text()
        else:
            existing_ids = {item.identifier for item in app.conversations()}
    if app.selected_conversation_id() != conversation_id:
        raise GeminiError("conversation changed before sending")
    if not app.set_composer_text(prompt):
        raise GeminiError(
            "could not write into the composer; "
            "check that the Gemini window is not showing a dialog"
        )
    if app.selected_conversation_id() != conversation_id:
        raise GeminiError("conversation changed before sending")
    console.note("press send")
    app.press_send()

    if args.no_wait:
        result = {
            "sent": True, "prompt": prompt, "mode": mode,
            "model": model, "conversation": start_title,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else "sent")
        return 0

    answer, title, elapsed = stream_until_done(
        app, console, args.timeout, args.stream, conversation_id=conversation_id,
        existing_ids=existing_ids, previous_text=previous_text,
        auto_approve=args.auto_approve,
    )

    if args.json:
        print(json.dumps({
            "answer": answer,
            "prompt": prompt,
            "conversation": title or start_title,
            "mode": mode,
            "model": model,
            "folder": folder,
            "seconds": round(elapsed, 1),
        }, ensure_ascii=False, indent=2))
    elif not args.stream:
        print(answer)
    else:
        print()
    return 0


def cmd_folders(args) -> int:
    app = open_app(args)
    choices = app.folder_choices()
    attached = app.attached_folders()
    if args.json:
        print(json.dumps({"attached": attached,
                          "available": [{"name": n, "path": p} for n, p in choices]},
                         ensure_ascii=False, indent=2))
        return 0
    if attached:
        print(f"attached: {', '.join(attached)}")
    for name, path in choices:
        print(f"{name:20} {path}")
    if not choices and not attached:
        print("no folders offered right now (open a new chat and retry)")
    return 0


def cmd_read(args) -> int:
    app = open_app(args)
    rows = []
    for row in app.rows():
        text = app.row_text(row)
        if text.strip():
            rows.append(text)
    if args.last:
        rows = rows[-args.last:]
    if args.json:
        print(json.dumps({
            "conversation": app.window_title(),
            "messages": rows,
            "generating": app.is_generating(),
        }, ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(rows))
    return 0


def cmd_new(args) -> int:
    app = open_app(args)
    app.new_chat()
    time.sleep(0.8)
    print(app.window_title())
    return 0


def cmd_status(args) -> int:
    app = open_app(args)
    info = format_status(app)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        for k, v in info.items():
            print(f"{k:12} {v}")
    return 0


def cmd_mode(args) -> int:
    app = open_app(args)
    if not args.value:
        print(app.current_mode())
        return 0
    print(app.set_mode(args.value))
    return 0


def cmd_chats(args) -> int:
    app = open_app(args)
    convs = app.conversations()
    limit = len(convs) if args.all else args.limit
    for c in convs[:limit]:
        print((c.description or "").replace("，已固定", "").strip())
    return 0


def cmd_open(args) -> int:
    app = open_app(args)
    app.open_conversation(" ".join(args.title))
    time.sleep(1.0)
    print(app.window_title())
    return 0


def cmd_wait(args) -> int:
    console = Console(False, False)
    app = open_app(args)
    answer, _title, elapsed = stream_until_done(
        app, console, args.timeout, False, auto_approve=args.auto_approve
    )
    if args.json:
        print(json.dumps({"answer": answer, "seconds": round(elapsed, 1)},
                         ensure_ascii=False, indent=2))
    else:
        print(answer)
    return 0


SKILL_NAME = "gemini-app-cli"


def _repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _skill_dest() -> str:
    home = os.environ.get("DSH_HOME") or os.path.join(os.path.expanduser("~"), ".dsh")
    return os.path.join(home, "skills", SKILL_NAME)


def cmd_skill(args) -> int:
    source = os.path.join(_repo_root(), "skills", SKILL_NAME)
    dest = _skill_dest()
    action = args.action

    if action == "status":
        if os.path.islink(dest) and os.path.realpath(dest) == os.path.realpath(source):
            print(f"installed: {dest} -> {source}")
        elif os.path.exists(dest):
            print(f"present but not ours: {dest}")
        else:
            print(f"not installed (run: gcli skill install)")
        return 0

    if action == "uninstall":
        if os.path.islink(dest) and os.path.realpath(dest) == os.path.realpath(source):
            os.unlink(dest)
            print(f"removed {dest}")
            return 0
        print(f"nothing to remove at {dest}")
        return 0

    if not os.path.isfile(os.path.join(source, "SKILL.md")):
        print(f"error: skill not found at {source}", file=sys.stderr)
        return 2
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    if os.path.islink(dest) or os.path.isfile(dest):
        os.unlink(dest)
    elif os.path.isdir(dest):
        print(f"error: {dest} is a real directory; move it away first", file=sys.stderr)
        return 2
    os.symlink(source, dest)
    print(f"installed {dest} -> {source}")
    print("start a new DeepSeek Harness session (or keep working) and the skill appears as")
    print(f"`{SKILL_NAME}` in the skill catalog")
    return 0


def cmd_doctor(args) -> int:
    print(f"gcli {__version__}")
    print(f"python      {sys.executable}")
    trusted = ax.is_trusted()
    print(f"accessibility permission: {trusted}")
    if not trusted:
        if getattr(args, "request", False):
            print("asking macOS for permission ...")
            ax.request_trust()
            trusted = ax.is_trusted()
            print(f"accessibility permission now: {trusted}")
        if not trusted:
            print("\nGrant it in System Settings > Privacy & Security > Accessibility:")
            print("  (add the app that runs this command, e.g. Terminal / DeepSeek Harness)")
            print("then re-run: gcli doctor")
            return 2
    app = open_app(args)
    info = format_status(app)
    for k, v in info.items():
        print(f"{k:24} {v}")
    try:
        comp = app.composer()
        print(f"{'composer found':24} {bool(comp)}")
        print(f"{'composer settable':24} {comp.settable('AXValue')}")
    except GeminiError as exc:
        print(f"composer error: {exc}")

    if getattr(args, "tree", False):
        from . import ax as axmod
        win = app.window()
        for depth, el in axmod.walk(win, 0, args.depth):
            bits = [f"{'  ' * depth}{el.role}"]
            if el.identifier:
                bits.append(f"id={el.identifier}")
            if el.description:
                bits.append(f"desc={el.description[:40]!r}")
            if el.title:
                bits.append(f"title={el.title[:40]!r}")
            print(" ".join(bits))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    known = {"ask", "send", "a", "read", "show", "new", "status", "mode", "chats",
             "list", "open", "wait", "doctor", "folders", "folder", "skill",
             "-h", "--help", "--version"}
    if argv and argv[0] not in known and not argv[0].startswith("-"):
        argv = ["ask", *argv]

    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0

    handlers = {
        "ask": cmd_ask, "send": cmd_ask, "a": cmd_ask,
        "read": cmd_read, "show": cmd_read,
        "new": cmd_new,
        "status": cmd_status,
        "mode": cmd_mode,
        "chats": cmd_chats, "list": cmd_chats,
        "open": cmd_open,
        "wait": cmd_wait,
        "doctor": cmd_doctor,
        "folders": cmd_folders, "folder": cmd_folders,
        "skill": cmd_skill,
    }
    try:
        return handlers[args.command](args)
    except TimeoutError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except NoPermission as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("Run: gcli doctor", file=sys.stderr)
        return 2
    except NotRunning as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except GeminiError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
