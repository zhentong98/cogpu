"""Every message must exist in both languages."""
import ast
import io
import os
from pathlib import Path
import re
import string
import sys
import tempfile
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1]/"lib"
sys.path.insert(0, str(LIB))
import words

# Not shown on their own: parts of other messages, patterns and what the model is asked.
QUIET = {"主机密钥", "挂载超时", "校验失败", "云盘", "没有名字", "无法确认", "只回复你好", "保存", "恢复", " 这个版本", "没有 ", "请选一个版本",
         "退出时云盘还在保存：", "。保存期间显卡继续计费。"}


def messages():
    """Find the text of every message in the source. A value becomes a 7."""
    for path in sorted(LIB.rglob("*.py")):
        if path.name == "words.py":
            continue
        trees, inner = [ast.parse(path.read_text(encoding="utf8"))], set()
        while trees:
            tree = trees.pop()
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and ast.unparse(node.func) in ("words.say", "say", "re.sub", "re.fullmatch", "re.search"):
                    inner.update(map(id, ast.walk(node)))
                if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node):
                    inner.add(id(node.body[0].value))
                if isinstance(node, ast.JoinedStr):
                    inner.update(id(part) for part in node.values)
                if id(node) in inner or not isinstance(node, (ast.Constant, ast.JoinedStr)):
                    continue
                if isinstance(node, ast.Constant):
                    text = node.value if isinstance(node.value, str) else ""
                    if "\nimport " in text:  # A program that runs on the GPU's machine
                        trees.append(ast.parse(text))
                        continue
                else:
                    text = "".join(part.value if isinstance(part, ast.Constant) else "7" for part in node.values)
                if re.search("[\u4e00-\u9fff]", text) and not {text, text.strip()} & QUIET:
                    # A value may come before or after it.
                    yield path.name, re.sub("^ (?! )", "7 ", re.sub("(?<! ) $", " 7", text.removeprefix("CC_ERROR=")))


class WordTests(unittest.TestCase):
    def test_every_message_has_an_english_text(self):
        found = list(messages())
        self.assertGreater(len(found), 230)
        for name, text in found:
            for line in re.split(r"[\n|]", re.sub("\x1b\\[[?0-9]*[a-zA-Z]", "", text)):
                with self.subTest(file=name, text=line):
                    self.assertNotRegex(words.english(line), words.CHINESE)

    def test_translations_are_well_formed(self):
        for chinese, english in words.MESSAGES:
            with self.subTest(chinese):
                self.assertNotRegex(english, words.CHINESE)
                used = {int(field) for _, field, _, _ in string.Formatter().parse(english) if field is not None}
                self.assertLessEqual(used, set(range(chinese.count("{}"))))
        texts = [chinese for chinese, _ in words.MESSAGES]
        self.assertEqual(len(texts), len(set(texts)))

    def test_keeps_the_codes_that_redraw_a_line(self):
        with patch.object(words, "language", return_value="en"):
            self.assertEqual(words.tell("\r\x1b[J已取消。"), "\r\x1b[JCancelled.")

    def test_translates_whole_lines(self):
        for chinese, english in (
                ("cogpu: 已取消。 请用 cogpu status 核对是否有显卡正在计费。", "cogpu: Cancelled. Run cogpu status to see whether a GPU is billing."),
                ("共 00:16  ·  这轮没有空卡  60 秒后再试 · 还可等 59:59 · Ctrl+C 取消",
                 "Total 00:16  ·  No free GPU in this round  next try in 60 s · 59:59 left · Ctrl+C cancels"),
                ("这一步出了问题：显存不足，请改用 cogpu --gpu A100 --wait。",
                 "Something went wrong on the GPU: Not enough GPU memory. Use cogpu --gpu A100 --wait."),
                ("cogpu: 这次没拿到显卡（A100、L4），请稍后再试。", "cogpu: No GPU was free this time (A100, L4). Try again later."),
                ("正在下载模型，20.5 / 45.5 GB，已有 42 秒没有收到数据", "Downloading the model, 20.5 / 45.5 GB, no data for 42 seconds"),
                ("Balance 100", "Balance 100"), ("新的消息", "新的消息")):
            self.assertEqual(words.english(chinese), english)

    def test_speaks_the_chosen_language(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(words, "FILE", Path(folder)/"cogpu/language"), \
                patch.dict(os.environ, LC_ALL="", LC_MESSAGES="", LANG="zh_CN.UTF-8"):
            os.environ.pop("COGPU_LANGUAGE", None)
            for saved, expected in ((None, "已取消。\n"), ("en", "Cancelled.\n"), ("zh", "已取消。\n")):
                if saved:
                    words.save(saved)
                with patch.object(sys, "stderr", io.StringIO()) as shown, words.spoken():
                    print("已取消。", file=sys.stderr)
                self.assertEqual(shown.getvalue(), expected)
            with patch.object(words, "saved", return_value=None):
                for value, expected in (("zh_TW.UTF-8", "zh"), ("en_US.UTF-8", "en"), ("ms_MY.UTF-8", "en"), ("C.UTF-8", "en")):
                    with patch.dict(os.environ, LANG=value):
                        if os.name != "nt" or value[:2] != "C.":
                            self.assertEqual(words.language(), expected)
            self.assertRaises(ValueError, words.save, "fr")


if __name__ == "__main__":
    unittest.main()
