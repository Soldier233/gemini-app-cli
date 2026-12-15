"""High-level control of the Gemini macOS app through the Accessibility API."""

from __future__ import annotations

import os
import subprocess
import time

from . import ax

APP_PATH = "/Applications/Gemini.app"
BUNDLE_ID = "com.google.GeminiMacOS"

MAIN_ANCHOR = "tab_stop_model_selector"
FOLDER_BUTTON = "文件夹"
ADD_FOLDER_ITEM = "添加新文件夹"
FILE_PANEL_TITLE = "打开"
CHOOSE_FOLDER_BUTTON = "选择文件夹"
STOP_BUTTON = "stop_button"
SCRUBBER = "chat.turnNavigationScrubber"
# Inline permission cards ("要允许 Gemini 使用 “run shell” 吗？") show three
# buttons. "始终允许" persists the approval for that tool on the account/device;
# "允许一次" only answers this one prompt.
PERMISSION_ALLOW = ("始终允许", "Always allow")
PERMISSION_ALLOW_ONCE = ("允许一次", "Allow once")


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
    def window(self, attempts: int = 12) -> ax.Element:
        for _ in range(attempts):
            for child in self.root.children():
                if child.role == "AXWindow":
                    return child
            time.sleep(0.2)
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

    # -- inline permission cards --------------------------------------------
    @staticmethod
    def _button_label(btn: ax.Element) -> str:
        return (btn.description or btn.title or "").strip()

    def permission_approval_button(self, always: bool = True) -> ax.Element | None:
        """Return the approve button of a visible inline permission card."""
        try:
            win = self.window()
        except GeminiError:
            return None

        def buttons(labels):
            return ax.find_all(
                win,
                lambda e: e.role == "AXButton" and e.enabled
                and self._button_label(e) in labels,
                max_depth=30, skip_roles=("AXMenuBar",),
            )

        primary = PERMISSION_ALLOW if always else PERMISSION_ALLOW_ONCE
        companion = PERMISSION_ALLOW_ONCE if always else PERMISSION_ALLOW
        candidates = buttons(primary)
        # Require the sibling choice as well, so an unrelated control that
        # happens to carry the same label is never pressed.
        if not candidates or not buttons(companion):
            return None
        return candidates[0]

    def approve_permission_card(self, always: bool = True) -> str | None:
        """Press "Always allow" on an inline permission card, if one is shown.

        Returns the pressed label, or None when there is no prompt to answer.
        """
        btn = self.permission_approval_button(always=always)
        if btn is None:
            return None
        label = self._button_label(btn)
        if not self.root.get("AXFrontmost"):
            self.root.set_bool("AXFrontmost", True)
            time.sleep(0.3)
        center = btn.center()
        if center is None:
            btn.press()
        else:
            ax.click(*center)
        return label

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
        # File tasks can end with a separate backup banner below the reply.
        if len(parts) == 2 and parts[0] == "info" and ax.find_first(
            row, lambda e: e.role == "AXLink"
            and (e.value or e.title or e.description) in ("查看备份", "View backup"),
        ):
            return ""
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

    def selected_conversation_id(self) -> str | None:
        """A title may change mid-reply. Use the selected sidebar item instead."""
        selected = ax.find_first(
            self.window(),
            lambda e: e.identifier.startswith("sidebar.conversation.")
            and e.get("AXSelected") is True,
            max_depth=12, skip_roles=("AXMenuBar",),
        )
        return selected.identifier if selected else None

    def open_conversation(self, title: str) -> None:
        wanted = title.strip()
        for btn in self.conversations():
            desc = (btn.description or "").replace("，已固定", "").strip()
            if wanted and wanted in desc:
                btn.press()
                return
        raise GeminiError(f"conversation not found: {title!r}")

    # -- folders -----------------------------------------------------------
    def attached_folders(self) -> list[str]:
        """Names of the folder chips currently attached to the composer."""
        try:
            main = self.main_group()
        except GeminiError:
            return []
        known = {FOLDER_BUTTON, "附加", "共享屏幕", "移除", "提交", "对话", "任务"}
        chips = []
        for child in main.children():
            if child.role != "AXButton":
                continue
            desc = (child.description or "").strip()
            if not desc or desc in known:
                continue
            if desc.startswith("使用麦克风") or desc.endswith("选择模型"):
                continue
            chips.append(desc)
        return chips

    def _open_folder_menu(self):
        """Press the folder button and return the open menu, or None."""
        if self.root.get("AXFrontmost"):
            ax.post_key(ax.KEY_ESCAPE)  # never dismiss another app's menu
            time.sleep(0.35)
        main = self.main_group()
        button = ax.find_first(
            main, lambda e: e.role == "AXButton" and e.description == FOLDER_BUTTON,
            max_depth=4,
        )
        if button is None:
            return None
        button.press()
        for _ in range(15):
            time.sleep(0.35)
            menus = ax.find_all(self.root, lambda e: e.role == "AXMenu",
                                max_depth=14, skip_roles=("AXMenuBar", "AXOutline"))
            for menu in menus:
                if any(ADD_FOLDER_ITEM in (k.title or "") for k in menu.children()):
                    return menu
        return None

    def folder_choices(self) -> list[tuple[str, str]]:
        """Folders the app offers in its own menu, as (name, path)."""
        ax.post_key(ax.KEY_ESCAPE)
        time.sleep(0.3)
        menu = self._open_folder_menu()
        if menu is None:
            return []
        choices = []
        for _depth, el in ax.walk(menu, 0, 6):
            if el.role == "AXMenuItem" and el.title and ADD_FOLDER_ITEM not in el.title:
                if "AXPress" in el.action_names():
                    choices.append((el.title, el.value or ""))
        ax.post_key(ax.KEY_ESCAPE)      # do not leave the menu open
        return choices

    @staticmethod
    def _same_path(a: str, b: str) -> bool:
        if not a or not b or not os.path.isabs(os.path.expanduser(a)):
            return False
        return os.path.realpath(os.path.expanduser(a)) == os.path.realpath(os.path.expanduser(b))

    def _allow_folder_access(self, target: str, timeout: float = 10.0) -> bool:
        """Answer the 'allow Gemini to access this folder' sheet, if shown.

        The sheet lands a second or two after the picker closes, so this waits
        rather than sampling once: a missed press leaves the sheet up and the
        folder silently unattached.
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            sheet = ax.find_first(self.window(), lambda e: e.role == "AXSheet", max_depth=6)
            if sheet is not None:
                allow = ax.find_first(
                    sheet,
                    lambda e: e.role == "AXButton" and (e.description or e.title) in ("允许", "Allow"),
                    max_depth=6,
                )
                # macOS wraps individual path components in bidi isolates.
                text = "\n".join(ax.all_text(sheet)).translate(
                    str.maketrans("", "", "\u2066\u2067\u2068\u2069")
                )
                if allow is not None and any(self._same_path(line, target) for line in text.splitlines()):
                    allow.press()
                    time.sleep(0.8)
                    return True
            time.sleep(0.3)
        return False

    def detach_folder(self) -> None:
        main = self.main_group()
        remove = ax.find_first(
            main, lambda e: e.role == "AXButton" and e.description == "移除", max_depth=4
        )
        if remove is not None:
            remove.press()
            time.sleep(0.8)

    def attach_folder(self, path: str, deadline: float = 45.0) -> str:
        """Give the current conversation a working folder.

        Returns "recent" for a verified menu path or "picked" for the file picker.
        """
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(target):
            raise GeminiError(f"not a directory: {path}")
        name = os.path.basename(target.rstrip("/")) or target

        end = time.time() + deadline

        def time_left() -> float:
            remaining = end - time.time()
            if remaining <= 0:
                raise GeminiError(
                    "attaching the folder timed out; Gemini may be busy. "
                    "Try again, or pick the folder once by hand in the app."
                )
            return remaining

        # A chip exposes only the basename. Two workspaces can both be "docs".
        if self.attached_folders():
            self.detach_folder()
            if name in self.attached_folders():
                raise GeminiError("cannot verify the attached path; start a new task")

        # 1) the app's own menu already offers this folder
        menu = self._open_folder_menu()
        if menu is not None:
            entry = None
            for _depth, el in ax.walk(menu, 0, 6):
                if el.role != "AXMenuItem" or not el.title or el.title == ADD_FOLDER_ITEM:
                    continue
                if "AXPress" not in el.action_names():
                    continue
                if self._same_path(el.value or "", target):
                    entry = el
                    break
            if entry is not None:
                entry.press()
                self._allow_folder_access(target)
                time.sleep(0.8)
                if name in self.attached_folders():
                    return "recent"

            add = ax.find_first(menu, lambda e: ADD_FOLDER_ITEM in (e.title or ""), max_depth=4)
            if add is None:
                raise GeminiError("'add folder' entry not found in the folder menu")
            add.press()
        else:
            raise GeminiError("folder button not available in this conversation")

        time_left()
        return self._pick_folder(target, name)

    def _pick_folder(self, target: str, name: str) -> str:
        """Pick a folder through the macOS file panel."""
        panel = None
        for _ in range(24):
            time.sleep(0.5)
            panel = ax.find_first(
                self.root,
                lambda e: (e.role == "AXSheet" and e.identifier == "open-panel")
                or (e.role == "AXWindow" and e.title == FILE_PANEL_TITLE),
                max_depth=4,
            )
            if panel is not None:
                break
        if panel is None:
            raise GeminiError("file panel did not appear")

        if panel.role == "AXSheet":
            self._navigate_folder_sheet(panel, target, name)
        else:
            self._select_folder_item(panel, target, name)

        choose = ax.find_first(
            panel,
            lambda e: e.role == "AXButton" and e.title == CHOOSE_FOLDER_BUTTON,
            max_depth=14, skip_roles=("AXOutline", "AXTable", "AXList", "AXBrowser"),
        )
        if choose is None or not choose.enabled:
            self._cancel_panel(panel)
            raise GeminiError("the file panel did not accept the selection")
        choose.press()
        time.sleep(1.0)
        self._allow_folder_access(target)
        for _ in range(16):
            if name in self.attached_folders():
                return "picked"
            time.sleep(0.3)
        raise GeminiError(f"picked {name!r} but no folder chip appeared")

    def _navigate_folder_sheet(self, panel: ax.Element, target: str, name: str):
        """Go directly to the folder in a sheet, including in list view."""
        def control(identifier):
            return ax.find_first(panel, lambda e: e.identifier == identifier, max_depth=6)

        if not self.root.get("AXFrontmost"):
            activate()
            time.sleep(0.5)
        choose = control("OKButton")
        if not (choose and choose.title == CHOOSE_FOLDER_BUTTON and self.root.get("AXFrontmost")):
            raise GeminiError("Gemini's folder picker is not active")
        ax.post_key(ax.KEY_G, ax.kCGEventFlagMaskCommand | ax.kCGEventFlagMaskShift)
        for _ in range(20):
            time.sleep(0.1)
            field = control("PathTextField")
            if field and field.get("AXFocused"):
                break
        else:
            raise GeminiError("Go to Folder did not open")

        # Let the sheet finish presenting before replacing a remembered path.
        time.sleep(0.4)
        path = os.path.join(target, "")
        if field.set_str("AXValue", path) != 0:
            raise GeminiError("could not set the folder path")
        # The selected suggestion exposes the full path, unlike the location
        # pop-up, which only displays the last component.
        for _ in range(25):
            time.sleep(0.15)
            sheet = control("GoToWindow")
            row = ax.find_first(sheet, lambda e: e.role == "AXRow" and e.get("AXSelected"),
                                max_depth=5, skip_roles=())
            if ax.find_first(row, lambda e: e.role == "AXList"
                             and self._same_path(e.identifier, target), max_depth=3):
                break
        else:
            raise GeminiError("Go to Folder did not select the requested path")
        if not (field.value == path and field.get("AXFocused") and self.root.get("AXFrontmost")):
            raise GeminiError("folder path or focus changed before confirmation")
        ax.post_key(ax.KEY_RETURN)
        for _ in range(25):
            time.sleep(0.15)
            location = control("where popup")
            if not control("PathTextField") and location and location.value == name:
                listing = control("ListView")
                if listing and listing.get("AXSelectedRows"):
                    raise GeminiError("unexpected selection inside the requested folder")
                return
        raise GeminiError(f"could not verify the destination folder {name!r}")

    def _select_folder_item(self, panel: ax.Element, target: str, name: str):
        """Select an item in the standalone file panel."""
        time.sleep(1.0)
        panel.perform("AXRaise")
        time.sleep(0.5)
        parent = os.path.dirname(target) or "/"
        if not self._panel_shows_dir(panel, parent):
            self._panel_sidebar_goto(panel, parent)
        if not self._panel_shows_dir(panel, parent):
            self._cancel_panel(panel)
            available = ", ".join(f"{n}" for n, _p in self.folder_choices())
            raise GeminiError(
                f"the file panel opened in a different folder, so {name!r} cannot be "
                f"picked automatically. Choose it once by hand in the Gemini app; it "
                f"then shows up in the folder menu and `--folder` works from then on. "
                f"Folders the app already offers: {available or '(none)'}"
            )
        item = self._find_panel_item(panel, name)
        if item is None:
            self._cancel_panel(panel)
            available = ", ".join(f"{n} ({p})" for n, p in self.folder_choices())
            raise GeminiError(
                f"{name!r} is not visible in the file panel, which opens at the last "
                f"folder used. Pick it once by hand in the Gemini app and it becomes a "
                f"recent folder. Currently offered: {available or '(none)'}"
            )
        center = self._reveal_panel_item(panel, item)
        if center is None:
            self._cancel_panel(panel)
            raise GeminiError(f"could not scroll {name!r} into view in the file panel")
        ax.click(*center)
        time.sleep(0.6)

    def _panel_shows_dir(self, panel: ax.Element, directory: str) -> bool:
        """True when the panel's visible listing matches the real directory."""
        try:
            expected = set(os.listdir(directory))
        except OSError:
            return False
        lists = ax.find_all(panel, lambda e: e.role == "AXList", max_depth=10, skip_roles=())
        lists.sort(key=lambda l: len(l.children()), reverse=True)
        for lst in lists[:2]:
            names = set()
            # sampling keeps this cheap when the app is busy
            for item in lst.children()[:24]:
                label = ax.find_first(item, lambda e: e.role == "AXTextField", max_depth=2)
                if label is not None and label.value:
                    names.add(label.value)
                if len(names) >= 12:
                    break
            if len(names) >= 3 and len(names & expected) >= max(3, len(names) * 0.5):
                return True
        return False

    def _panel_sidebar_goto(self, panel: ax.Element, directory: str) -> bool:
        """Jump to a directory using the panel's sidebar shortcuts."""
        wanted = os.path.basename(directory.rstrip("/")) or "/"
        rows = ax.find_all(panel, lambda e: e.role == "AXRow", max_depth=8, skip_roles=())
        for row in rows:
            label = None
            for _depth, el in ax.walk(row, 0, 3):
                if el.role in ("AXStaticText", "AXTextField"):
                    label = el.value or el.title or el.description
                    if label:
                        break
            if label != wanted:
                continue
            center = row.center()
            if center is None:
                continue
            ax.click(*center)
            time.sleep(1.5)
            if self._panel_shows_dir(panel, directory):
                return True
        return False

    def _find_panel_item(self, panel: ax.Element, name: str):
        lists = ax.find_all(panel, lambda e: e.role == "AXList", max_depth=10, skip_roles=())
        lists.sort(key=lambda l: len(l.children()), reverse=True)
        for lst in lists[:2]:
            for item in lst.children():
                label = ax.find_first(
                    item, lambda e: e.role == "AXTextField", max_depth=2
                )
                if label is not None and (label.value or "") == name:
                    return label
        return None

    @staticmethod
    def _panel_scroll_area(panel: ax.Element):
        """The scroll area around the panel's longest listing, if it scrolls."""
        lists = ax.find_all(panel, lambda e: e.role == "AXList", max_depth=10, skip_roles=())
        lists.sort(key=lambda l: len(l.children()), reverse=True)
        for lst in lists[:2]:
            area = lst.get("AXParent")
            if isinstance(area, ax.Element) and area.role == "AXScrollArea":
                bar = area.get("AXVerticalScrollBar")
                if isinstance(bar, ax.Element) and bar.settable("AXValue"):
                    return area, bar
        return None, None

    def _reveal_panel_item(self, panel: ax.Element, item: ax.Element):
        """Center of a list item, scrolling the listing until it is on screen.

        The panel lays every row out in one tall list, so a folder far down the
        alphabet sits outside the clipped viewport and cannot be clicked before
        the view scrolls to it.
        """
        center = item.center()
        if center is None:
            return None
        area, bar = self._panel_scroll_area(panel)
        if area is None:
            return center
        origin, extent = area.position(), area.size()
        if origin is None or extent is None:
            return center
        top, bottom = origin[1], origin[1] + extent[1]

        def visible(y: float) -> bool:
            return top + 2 <= y <= bottom - 2

        if visible(center[1]):
            return center

        samples: list[tuple[float, float]] = []
        value = 0.5
        for _ in range(6):
            if bar.set_number("AXValue", value) != 0:
                return None
            time.sleep(0.35)
            moved = item.center()
            if moved is None:
                return None
            if visible(moved[1]):
                return moved
            samples.append((value, moved[1]))
            if len(samples) >= 2:
                (v1, y1), (v2, y2) = samples[-2], samples[-1]
                slope = (y2 - y1) / (v2 - v1) if v2 != v1 else 0.0
                if slope:
                    middle = (top + bottom) / 2.0
                    nxt = min(1.0, max(0.0, v2 + (middle - y2) / slope))
                    if all(abs(nxt - v) >= 0.01 for v, _y in samples):
                        value = nxt
                        continue
                break
            # The first sample only says which way the listing has to move.
            value = 1.0 if moved[1] > bottom else 0.0
        return None

    def _cancel_panel(self, panel: ax.Element) -> None:
        cancel = ax.find_first(
            panel, lambda e: e.role == "AXButton" and e.title == "取消",
            max_depth=14, skip_roles=(),
        )
        if cancel is not None:
            cancel.press()
            time.sleep(0.8)

    # -- actions -----------------------------------------------------------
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
