"""Offline macOS tests. No running Gemini, permissions or account required."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

from geminicli import ax, cli
from geminicli.gemini import GeminiApp, GeminiError


def element(role, *children, ident="", value="", title="", **attrs):
    node = Mock(role=role, identifier=ident, value=value, title=title, description="")
    node.children.return_value = list(children)
    node.get.side_effect = attrs.get
    node.str_attr.side_effect = {"AXValue": value}.get
    return node


class TaskReplyTests(unittest.TestCase):
    def test_new_task_json_uses_the_verified_chat_and_send_time_model(self):
        app = Mock()
        app.is_generating.return_value = False
        app.rows.return_value = []
        app.conversations.return_value = [element("AXButton", ident="old")]
        app.selected_conversation_id.side_effect = [None] * 4 + ["new"] * 4
        app.set_mode.return_value = app.current_mode.return_value = "task"
        app.model_name.side_effect = ["example"]
        app.attach_folder.return_value = "picked"
        app.window_title.side_effect = ["Gemini", "Task", "Task"]
        app.answer_text.return_value = "done"
        with patch.object(cli, "open_app", return_value=app), patch.object(cli.time, "sleep"), \
                patch.object(cli.time, "time", side_effect=range(1, 15)), redirect_stdout(io.StringIO()) as out:
            rc = cli.main(["ask", "--mode", "task", "--folder", "/tmp/docs", "--json", "test"])
        self.assertEqual(rc, 0)
        app.press_send.assert_called_once()
        result = json.loads(out.getvalue())
        self.assertEqual((result["answer"], result["conversation"], result["model"], result["folder"]),
                         ("done", "Task", "example", "picked"))

    def test_file_card_and_backup_banner_are_not_the_reply(self):
        app = GeminiApp.__new__(GeminiApp)
        answer = element("AXRow", element("AXGroup",
            element("AXStaticText", value="OK-123"),
            element("AXStaticText", value="result.txt"),
            element("AXStaticText", value="12月1日 上午10:30"),
            element("AXButton", ident="cua_artifact_open_button"),
        ))
        banner = element("AXRow", element("AXStaticText", value="info"),
                         element("AXTextArea", element("AXLink", value="查看备份"),
                                 value="已备份。查看备份"))
        app.rows = Mock(return_value=[answer, banner, element("AXRow")])
        self.assertEqual(app.answer_text(), "OK-123")
        self.assertEqual(app.row_text(banner), "")

    def test_plain_text_and_file_only_replies_are_preserved(self):
        row = element("AXRow", element("AXStaticText", value="info"),
                      element("AXStaticText", value="meeting at 10:30"))
        self.assertEqual(GeminiApp.row_text(row), "info\nmeeting at 10:30")
        file_only = element("AXRow", element("AXStaticText", value="file.txt"),
                            element("AXStaticText", value="10:30"),
                            element("AXButton", ident="cua_artifact_open_button"))
        self.assertIn("file.txt", GeminiApp.row_text(file_only))

    def test_switch_during_read_does_not_stream_another_chat(self):
        app = Mock()
        app.selected_conversation_id.side_effect = ["a", "b"]
        app.answer_text.return_value = "unrelated reply"
        with redirect_stdout(io.StringIO()) as out, self.assertRaisesRegex(GeminiError, "gcli wait"):
            cli.stream_until_done(app, cli.Console(), 10, True)
        self.assertEqual(out.getvalue(), "")

    def test_switch_before_poll_stops_before_read(self):
        app = Mock()
        app.selected_conversation_id.return_value = "b"
        with self.assertRaises(GeminiError):
            cli.stream_until_done(app, cli.Console(), 10, False, conversation_id="a")
        app.answer_text.assert_not_called()

    def test_new_chat_can_acquire_id_and_change_title(self):
        app = Mock()
        app.selected_conversation_id.side_effect = [None, "a", "a", "a", "a"]
        app.is_generating.side_effect = [True, False]
        app.window_title.side_effect = ["Gemini", "Renamed"]
        app.answer_text.return_value = "reply"
        with patch.object(cli.time, "sleep"), patch.object(cli.time, "time", side_effect=range(1, 12)):
            result = cli.stream_until_done(app, cli.Console(), 10, False)
        self.assertEqual(result[:2], ("reply", "Renamed"))

    def test_existing_chat_cannot_be_bound_to_a_new_prompt(self):
        app = Mock()
        app.selected_conversation_id.side_effect = [None, "old"]
        with patch.object(cli.time, "sleep"), self.assertRaises(GeminiError):
            cli.stream_until_done(app, cli.Console(), 10, True, existing_ids={"old"})
        app.answer_text.assert_not_called()

    def test_current_chat_does_not_stream_previous_reply(self):
        app = Mock()
        app.selected_conversation_id.return_value = "a"
        app.answer_text.side_effect = ["previous", "new", "new"]
        app.is_generating.return_value = False
        with patch.object(cli.time, "sleep"), redirect_stdout(io.StringIO()) as out, \
                patch.object(cli.time, "time", side_effect=range(1, 12)):
            cli.stream_until_done(app, cli.Console(), 10, True, previous_text="previous")
        self.assertEqual(out.getvalue(), "new")

    def test_repeated_answer_allowed_after_generation(self):
        app = Mock()
        app.selected_conversation_id.return_value = "a"
        app.answer_text.return_value = "OK"
        app.is_generating.side_effect = [True, False, False]
        with patch.object(cli.time, "sleep"), patch.object(cli.time, "time", side_effect=range(1, 12)):
            result = cli.stream_until_done(app, cli.Console(), 10, False, previous_text="OK")
        self.assertEqual(result[0], "OK")

    def test_missing_selection_does_not_expose_text(self):
        app = Mock()
        app.selected_conversation_id.return_value = None
        with patch.object(cli.time, "time", side_effect=[1, 12]), self.assertRaises(GeminiError):
            cli.stream_until_done(app, cli.Console(), 0, True)
        app.answer_text.assert_not_called()

    def test_permission_card_is_answered_with_always_allow(self):
        allow = element("AXButton")
        allow.description = "始终允许"
        allow.center.return_value = (120.0, 340.0)
        once = element("AXButton")
        once.description = "允许一次"
        win = element("AXWindow", allow, once)
        app = GeminiApp.__new__(GeminiApp)
        app.root = element("AXApplication", AXFrontmost=True)
        app.window = Mock(return_value=win)
        with patch.object(ax, "click") as click:
            self.assertEqual(app.approve_permission_card(), "始终允许")
        click.assert_called_once_with(120.0, 340.0)

    def test_permission_button_requires_the_companion_choice(self):
        allow = element("AXButton")
        allow.description = "Always allow"
        win = element("AXWindow", allow)
        app = GeminiApp.__new__(GeminiApp)
        app.window = Mock(return_value=win)
        self.assertIsNone(app.permission_approval_button())

    def test_stream_auto_approve_answers_card_and_keeps_waiting(self):
        app = Mock()
        app.selected_conversation_id.return_value = "a"
        app.approve_permission_card.side_effect = ["始终允许", None, None]
        app.is_generating.side_effect = [False, True, False]
        app.answer_text.side_effect = ["等待输入", "done", "done"]
        app.window_title.return_value = "T"
        with patch.object(cli.time, "sleep"), \
                patch.object(cli.time, "time", side_effect=range(1, 30)):
            result = cli.stream_until_done(app, cli.Console(True), 10, False,
                                           conversation_id="a", auto_approve=True)
        self.assertEqual(result[0], "done")
        app.approve_permission_card.assert_called()

    def test_wait_timeout_returns_one_and_does_not_reread(self):
        app = Mock()
        app.is_generating.return_value = True
        app.answer_text.return_value = "partial"
        with patch.object(cli, "open_app", return_value=app), redirect_stderr(io.StringIO()), \
                patch.object(cli.time, "time", side_effect=[1, 1, 1, 2]), patch.object(cli.time, "sleep"):
            self.assertEqual(cli.main(["wait", "--timeout", "0.1"]), 1)
        app.answer_text.assert_called_once()


class FolderTests(unittest.TestCase):
    def test_a_basename_or_nonmatching_path_is_not_enough(self):
        self.assertFalse(GeminiApp._same_path("docs", "/right/docs"))
        self.assertFalse(GeminiApp._same_path("/wrong/docs", "/right/docs"))
        self.assertTrue(GeminiApp._same_path("/right/docs/", "/right/docs"))

    def test_folder_consent_is_specific_to_the_requested_name(self):
        app = GeminiApp.__new__(GeminiApp)
        allow = element("AXButton", title="允许")
        sheet = element("AXSheet", element("AXStaticText", value="允许访问“docs”吗？"),
                        element("AXStaticText", value="\u2066/right/\u2068docs\u2069\u2069"), allow)
        app.window = Mock(return_value=element("AXWindow", sheet))
        with patch("geminicli.gemini.time.time", side_effect=[0, 0, 2, 3, 3]), \
                patch("geminicli.gemini.time.sleep"):
            self.assertFalse(app._allow_folder_access("/other/docs"))
            allow.press.assert_not_called()
            self.assertTrue(app._allow_folder_access("/right/docs"))
            allow.press.assert_called_once()

    def test_go_to_folder_checks_selection_and_opens_the_requested_directory(self):
        app = GeminiApp.__new__(GeminiApp)
        app.root = element("AXApplication", AXFrontmost=True)
        path = "/tmp/测试 folder"
        field = element("AXTextField", ident="PathTextField", value=path + "/", AXFocused=True)
        field.set_str.return_value = 0
        row = element("AXRow", element("AXList", ident=path), AXSelected=True)
        choose = element("AXButton", ident="OKButton", title="选择文件夹")
        panel = element("AXSheet", choose, element("AXSheet", field, row, ident="GoToWindow"))

        def navigate(key, *flags):
            if key == ax.KEY_RETURN:
                panel.children.return_value = [choose, element("AXPopUpButton", ident="where popup",
                                                               value="测试 folder")]

        with patch("geminicli.gemini.time.sleep"), patch.object(ax, "post_key", side_effect=navigate):
            app._navigate_folder_sheet(panel, path, "测试 folder")
        field.set_str.assert_called_once_with("AXValue", path + "/")

    def test_return_does_not_inherit_shortcut_flags(self):
        with patch.object(ax, "_cg") as cg:
            cg.CGEventCreateKeyboardEvent.side_effect = [1, 2, 3, 4]
            ax.post_key(ax.KEY_G, ax.kCGEventFlagMaskCommand | ax.kCGEventFlagMaskShift)
            ax.post_key(ax.KEY_RETURN)
            self.assertEqual(cg.CGEventSetFlags.call_args_list[-3:],
                             [call(2, 0), call(3, 0), call(4, 0)])

    def test_nested_sheet_and_standalone_window(self):
        for role in ("AXSheet", "AXWindow"):
            with self.subTest(role=role), patch("geminicli.gemini.time.sleep"):
                app = GeminiApp.__new__(GeminiApp)
                choose = element("AXButton", title="选择文件夹")
                panel = element(role, choose, ident="open-panel" if role == "AXSheet" else "",
                                title="打开" if role == "AXWindow" else "")
                container = element("AXWindow", panel) if role == "AXSheet" else panel
                app.root = element("AXApplication", container)
                app._navigate_folder_sheet = Mock()
                app._select_folder_item = Mock()
                app._allow_folder_access = Mock()
                app.attached_folders = Mock(return_value=["docs"])
                self.assertEqual(app._pick_folder("/tmp/docs", "docs"), "picked")
                self.assertEqual(app._navigate_folder_sheet.called, role == "AXSheet")
                self.assertEqual(app._select_folder_item.called, role == "AXWindow")
                choose.press.assert_called_once()

    def test_wrong_parent_cannot_confirm_same_named_folder(self):
        app = GeminiApp.__new__(GeminiApp)
        app.root = element("AXApplication", AXFrontmost=True)
        field = element("AXTextField", ident="PathTextField", AXFocused=True)
        field.set_str.return_value = 0
        row = element("AXRow", element("AXList", ident="/wrong/docs"), AXSelected=True)
        panel = element("AXSheet", element("AXButton", ident="OKButton", title="选择文件夹"),
                        element("AXSheet", field, row, ident="GoToWindow"))
        with patch("geminicli.gemini.time.sleep"), patch.object(ax, "post_key") as post:
            with self.assertRaisesRegex(GeminiError, "requested path"):
                app._navigate_folder_sheet(panel, "/right/docs", "docs")
            post.assert_called_once_with(ax.KEY_G, ax.kCGEventFlagMaskCommand | ax.kCGEventFlagMaskShift)


if __name__ == "__main__":
    unittest.main()
