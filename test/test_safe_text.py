"""F-03 动态文本安全转义测试：safe_text 工具的 escape_text 核心行为。

（styles 防御与 legacy 页面接入契约随 legacy-streamlit 退役一并移除；
backend 层 escape_text 行为保持不变。）
"""

import path_setup
import unittest

from services.safe_text import escape_text


class EscapeTextTests(unittest.TestCase):
    """escape_text 核心行为。"""

    def test_escapes_html_tags(self) -> None:
        self.assertEqual(
            escape_text("<script>alert(1)</script>"),
            r"&lt;script&gt;alert\(1\)&lt;/script&gt;",
        )

    def test_escapes_ampersand(self) -> None:
        self.assertEqual(escape_text("A & B"), "A &amp; B")

    def test_escapes_markdown_special_chars(self) -> None:
        self.assertIn(r"\*\*", escape_text("**bold**"))
        self.assertIn(r"\[x\]", escape_text("[x](url)"))

    def test_plain_text_unchanged(self) -> None:
        self.assertEqual(escape_text("普通文本 123 abc"), "普通文本 123 abc")

    def test_filename_with_markdown_rendered_literal(self) -> None:
        self.assertIn(r"\*\*风险\*\*", escape_text("测试 (**风险**).jpg"))

    def test_quotes_kept_literal(self) -> None:
        self.assertEqual(escape_text("it's \"ok\""), "it's \"ok\"")

    def test_backslash_path_escaped(self) -> None:
        self.assertEqual(
            escape_text("C:\\path\\file.jpg"),
            "C:\\\\path\\\\file.jpg",
        )

    def test_non_string_coerced(self) -> None:
        self.assertEqual(escape_text(123), "123")
        self.assertEqual(escape_text(None), "None")


if __name__ == "__main__":
    unittest.main()
