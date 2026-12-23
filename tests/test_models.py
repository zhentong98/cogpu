"""Check named models against recorded Hugging Face answers. No network, no GPU."""
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"lib"))
import models
sys.path.pop(0)

SHA = "a"*64


def answer(*names, size=10**9, context=131072, **extra):
    return {"id": "Org/Some-GGUF", "sha": "rev", "gated": False, "gguf": {"context_length": context},
            "siblings": [{"rfilename": name, "size": size, "lfs": {"sha256": SHA}} for name in names], **extra}


class ModelTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patched = patch.object(models, "FOLDER", Path(folder.name)/"models")
        patched.start()
        self.addCleanup(patched.stop)

    def check(self, name, *answers):
        with patch.object(models, "ask", side_effect=answers):
            return models.check(name)

    def test_picks_a_common_version_and_skips_extras(self):
        info = answer("Some-Q8_0.gguf", "Some-UD-Q4_K_M.gguf", "MTP/mtp-Some-Q4_0.gguf", "imatrix.gguf",
                      "mmproj-BF16.gguf", "mmproj-F16.gguf", "README.md")
        spec = self.check("org/some-gguf", info)
        self.assertEqual(spec["model"], "Org/Some-GGUF:UD-Q4_K_M")
        self.assertEqual(set(spec["files"]), {"Some-UD-Q4_K_M.gguf", "mmproj-F16.gguf"})
        self.assertEqual((spec["weights"], spec["projector"]), ("Some-UD-Q4_K_M.gguf", "mmproj-F16.gguf"))
        self.assertEqual(self.check("org/some-gguf:q4_k_m", info)["weights"], "Some-UD-Q4_K_M.gguf")
        self.assertEqual(self.check("org/some-gguf:q8_0", info)["weights"], "Some-Q8_0.gguf")
        with self.assertRaisesRegex(RuntimeError, "没有 Q9 这个版本.*Q8_0"):
            self.check("org/some-gguf:Q9", info)

    def test_shards_stay_together(self):
        shards = [f"BF16/S-BF16-0000{n}-of-00002.gguf" for n in (1, 2)]
        spec = self.check("org/some-gguf:bf16", answer(*shards, "x/y/S-BF16.gguf"))
        self.assertEqual((sorted(spec["files"]), spec["weights"], spec["size"]), (shards, shards[0], 2*10**9))
        with self.assertRaisesRegex(RuntimeError, "不齐"):
            self.check("org/some-gguf:bf16", answer(shards[1]))

    def test_refuses_what_cannot_work(self):
        for info, reason in ((answer("a-Q4_0.gguf", gated="auto"), "同意条款"), (answer("a-Q4_0.gguf", context=32768), "32K"),
                             (answer("a-Q4_0.gguf", context=None), "上下文长度"), (answer("a b-Q4_0.gguf"), "不支持的字符"),
                             (answer("../a-Q4_0.gguf"), "不支持的字符"), (answer("a-Q4_0.gguf", size=None), "校验值")):
            with self.assertRaisesRegex(RuntimeError, reason):
                self.check("org/some-gguf", info)
        for name in ("plain", "a/b/c", "a/..", "a/b:", "a/b c"):
            with self.assertRaises(ValueError):
                self.check(name)

    def test_suggests_known_publishers_for_other_formats(self):
        with self.assertRaisesRegex(RuntimeError, "可以改用：unsloth/X-GGUF$"):
            self.check("org/x", answer("model.safetensors"), [{"id": "stranger/X-GGUF"}, {"id": "unsloth/X-GGUF"}])

    def test_checked_files_stay_pinned_without_a_network(self):
        spec = self.check("org/some-gguf", answer("a-Q4_0.gguf"))
        with patch.object(models, "ask", side_effect=AssertionError):
            self.assertEqual(models.load("ORG/some-gguf"), spec)
            self.assertEqual(models.load("Org/Some-GGUF:Q4_0"), spec)

    def test_fit(self):
        self.assertEqual([models.fit(size*1e9, "L4") for size in (12, 20, 30)], ["yes", "tight", "no"])
        self.assertEqual(models.fit(30e9, "A100"), "yes")


if __name__ == "__main__":
    main()
