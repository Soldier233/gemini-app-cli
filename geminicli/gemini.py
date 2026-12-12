"""High-level control of the Gemini macOS app through the Accessibility API."""

from __future__ import annotations

import subprocess
import time

from . import ax

APP_PATH = "/Applications/Gemini.app"
BUNDLE_ID = "com.google.GeminiMacOS"

MAIN_ANCHOR = "tab_stop_model_selector"
STOP_BUTTON = "stop_button"
SCRUBBER = "chat.turnNavigationScrubber"


class GeminiError(RuntimeError):
    pass


class NotRunning(GeminiError):
    pass


class NoPermission(GeminiError):
    pass


def find_pid() -> int | None:
    out = subprocess.run(
        ["pgrep", "-f", f"{APP_PATH}/Contents/MacOS/Gemini"],
        capture_output=True, text=True,
    ).stdout.split()
    return int(out[0]) if out else None


def launch() -> int:
    subprocess.run(["open", "-a", APP_PATH], check=False)
    for _ in range(80):
        pid = find_pid()
        if pid:
            time.sleep(1.0)
            return pid
        time.sleep(0.25)
    raise NotRunning("Gemini.app did not start")


def frontmost_bundle() -> str | None:
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True).stdout.strip()
        if not asn:
            return None
        info = subprocess.run(
            ["lsappinfo", "info", "-only", "bundleid", asn],
            capture_output=True, text=True,
        ).stdout
        # e.g. bundleID="com.apple.Terminal"
        for part in info.split('"'):
            if part.startswith("com.") or part.startswith("org."):
                return part
    except Exception:
        pass
    return None


def activate() -> None:
    subprocess.run(["open", "-a", APP_PATH], check=False)


class GeminiApp:
    """A live handle on the running Gemini app."""

    def __init__(self, timeout: float = 2.0, autolaunch: bool = True):
        if not ax.is_trusted():
            raise NoPermission(
                "Terminal/DeepSeek Harness needs Accessibility permission "
                "(System Settings > Privacy & Security > Accessibility)."
            )
        pid = find_pid()
        if pid is None:
            if not autolaunch:
                raise NotRunning("Gemini.app is not running")
            pid = launch()
        self.pid = pid
        self.timeout = timeout
        self.root = ax.app_element(pid, timeout)

    # -- lifecycle ---------------------------------------------------------
    def close(self):
        try:
            self.root.release()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- discovery ---------------------------------------------------------
    def window(self) -> ax.Element:
        for child in self.root.children():
            if child.role == "AXWindow":
                return child
        raise GeminiError("Gemini window not found")

    def _anchor(self, identifier: str) -> ax.Element | None:
        return ax.find_first(
            self.root, lambda e: e.identifier == identifier, max_depth=30
        )

    def main_group(self) -> ax.Element:
        """The content pane that holds composer, model selector and transcript."""
        anchor = self._anchor(MAIN_ANCHOR) or self._anchor(STOP_BUTTON)
        if anchor is not None:
            parent = anchor.get("AXParent")
            if isinstance(parent, ax.Element):
                return parent
        win = self.window()
        for child in win.children():
            if child.role == "AXGroup":
                for sub in child.children():
                    if sub.role == "AXSplitGroup":
                        groups = [g for g in sub.children() if g.role == "AXGroup"]
                        if groups:
                            return groups[-1]
        raise GeminiError("could not locate the main pane")

    def composer(self) -> ax.Element:
        main = self.main_group()
        ta = ax.find_first(
            main, lambda e: e.role in ("AXTextArea", "AXTextField"), max_depth=6
        )
        if ta is None:
            raise GeminiError("composer text field not found")
        return ta

    def transcript(self) -> ax.Element:
        main = self.main_group()
        for child in main.children():
            if child.role == "AXScrollArea" and ax.find_first(
                child, lambda e: e.role == "AXRow", max_depth=6
            ):
                return child
        raise GeminiError("transcript not found")

    def rows(self) -> list[ax.Element]:
        try:
            transcript = self.transcript()
        except GeminiError:
            return []
        return ax.find_all(transcript, lambda e: e.role == "AXRow", max_depth=6)

    # -- state -------------------------------------------------------------
    def is_generating(self) -> bool:
        try:
            main = self.main_group()
        except GeminiError:
            return False
        btn = ax.find_first(main, lambda e: e.identifier == STOP_BUTTON, max_depth=4)
        if btn is None:
            return False
        return btn.enabled

    def model_name(self) -> str:
        btn = self._anchor(MAIN_ANCHOR)
        if btn is None:
            return ""
        desc = btn.description
        return desc.split("，")[0].split(",")[0].strip()

    def turn_count(self) -> int:
        scr = self._anchor(SCRUBBER)
        if scr is None:
            return 0
        desc = scr.description or ""
        digits = "".join(ch for ch in desc if ch.isdigit())
        return int(digits) if digits else 0

    def window_title(self) -> str:
        try:
            return self.window().title
        except GeminiError:
            return ""

    # -- message text ------------------------------------------------------
    @staticmethod
    def row_text(row: ax.Element) -> str:
        """Readable text of one transcript row."""
        parts = ax.all_text(row)
        # de-duplicate consecutive repeats produced by nested hosting views
        out = []
        for part in parts:
            if not out or out[-1] != part:
                out.append(part)
        text = "\n".join(out)
        # U+FFFC marks inline media/citation chips the app renders in place
        text = text.replace("\ufffc", "")
        lines = [line.rstrip() for line in text.split("\n")]
        cleaned = []
        for line in lines:
            if not line.strip() and (not cleaned or not cleaned[-1].strip()):
                continue
            cleaned.append(line)
        return "\n".join(cleaned).strip()

    def last_row_text(self) -> str:
        rows = self.rows()
        if not rows:
            return ""
        return self.row_text(rows[-1])

    def answer_text(self) -> str:
        """Text of the most recent populated row (the live answer)."""
        for row in reversed(self.rows()):
            text = self.row_text(row)
            if text.strip():
                return text
        return ""

    def transcript_text(self) -> str:
        return "\n\n".join(
            self.row_text(r) for r in self.rows()
        )

    # -- mode --------------------------------------------------------------
    MODE_IDS = {
        "ask": "chat-input-mode-ask",
        "chat": "chat-input-mode-ask",
        "对话": "chat-input-mode-ask",
        "task": "chat-input-mode-assign",
        "assign": "chat-input-mode-assign",
        "任务": "chat-input-mode-assign",
    }

    def current_mode(self) -> str:
        main = self.main_group()
        for mode, ident in (("task", "chat-input-mode-assign"), ("ask", "chat-input-mode-ask")):
            btn = ax.find_first(main, lambda e, i=ident: e.identifier == i, max_depth=4)
            if btn is not None and btn.get("AXSelected") is True:
                return mode
        return "unknown"

    def set_mode(self, mode: str) -> str:
        ident = self.MODE_IDS.get(mode.lower() if mode.isascii() else mode)
        if ident is None:
            raise GeminiError(f"unknown mode: {mode!r} (use ask or task)")
        main = self.main_group()
        btn = ax.find_first(main, lambda e: e.identifier == ident, max_depth=4)
        if btn is None:
            raise GeminiError(f"mode button {ident} not found")
        if btn.get("AXSelected") is not True:
            btn.press()
            time.sleep(0.5)
        return self.current_mode()

    # -- navigation --------------------------------------------------------
    def new_chat(self) -> None:
        btn = ax.find_first(
            self.root,
            lambda e: e.role == "AXButton" and e.description == "发起新对话",
            max_depth=10,
        )
        if btn is None:
            raise GeminiError("new-chat button not found")
        btn.press()

    def conversations(self) -> list[ax.Element]:
        """Sidebar conversation buttons, newest first."""
        return ax.find_all(
            self.root,
            lambda e: e.identifier.startswith("sidebar.conversation."),
            max_depth=12,
            skip_roles=(),
        )

    def open_conversation(self, title: str) -> None:
        wanted = title.strip()
        for btn in self.conversations():
            desc = (btn.description or "").replace("，已固定", "").strip()
            if wanted and wanted in desc:
                btn.press()
                return
        raise GeminiError(f"conversation not found: {title!r}")

    # -- actions -----------------------------------------------------------
    def focus_composer(self) -> None:
        activate()
        time.sleep(0.15)
        comp = self.composer()
        comp.focus()

    def set_composer_text(self, text: str) -> bool:
        """Try to write into the composer directly (no keystrokes)."""
        comp = self.composer()
        err = comp.set_str("AXValue", text)
        if err != 0:
            return False
        got = comp.value
        return (got or "").strip() == text.strip()

    def press_send(self, wait_ui: float = 0.2) -> None:
        """Press the send button (no focus needed), falling back to Return."""
        time.sleep(wait_ui)
        try:
            main = self.main_group()
        except GeminiError:
            main = None
        if main is not None:
            btn = ax.find_first(
                main, lambda e: e.identifier == "send_button", max_depth=4
            )
            if btn is not None and btn.enabled:
                btn.press()
                return
        self.composer().focus()
        ax.post_key(ax.KEY_RETURN)

    def send(self, wait_ui: float = 0.4) -> None:
        """Press the send affordance (or Return if none is exposed)."""
        time.sleep(wait_ui)
        main = self.main_group()
        for name in ("发送", "Send", "send"):
            btn = ax.find_first(
                main,
                lambda e: e.role == "AXButton" and (
                    e.description == name or e.title == name
                    or e.identifier in ("send_button", "sendButton")
                ),
                max_depth=4,
            )
            if btn is not None:
                btn.press()
                return
        # fall back to pressing Return in the focused composer
        self.composer().focus()
        ax.post_key(ax.KEY_RETURN)

    def press_return(self) -> None:
        self.composer().focus()
        ax.post_key(ax.KEY_RETURN)
