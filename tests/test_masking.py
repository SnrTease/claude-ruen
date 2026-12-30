import unittest

from ruen.errors import RuenError
from ruen.masking import cyrillic_ratio, mask, unmask


class MaskingTest(unittest.TestCase):
    def assertKept(self, text, *fragments, **options):
        masked = mask(text, **options)
        self.assertEqual(list(masked.kept.values()), list(fragments))
        self.assertEqual(unmask(masked.text, masked.kept), text)

    def test_code(self):
        fence = "```python\nprint('привет')\n\n# `x`\n```"
        self.assertKept(f"Исправь:\n{fence}\nи всё", fence)
        self.assertKept("Код:\n~~~\nа\n~~~\nконец", "~~~\nа\n~~~")
        self.assertKept("Обрыв:\n```\nх = 1\nконец", "```\nх = 1\nконец")
        self.assertKept("вызови `main()` и ``a ` b`` потом", "`main()`", "``a ` b``")

    def test_windows_paths(self):
        for path in (
            r"C:\Projects\ruen\cli.py",
            r"C:\Program Files (x86)\App\run.exe",
            r"C:\Users\My PC\код\отчёт.txt",
            r"\\server\share\file.txt",
            r"%APPDATA%\ruen\config.toml",
            r"src\ruen\cli.py:42",
            r"..\lib\a.py",
            "D:/work/a.txt",
        ):
            with self.subTest(path):
                self.assertKept(f"открой {path}, пожалуйста", path)
                self.assertKept(f"открой {path}.", path)

    def test_posix_paths(self):
        for path in (
            "/usr/local/bin/ruen",
            "~/.config/ruen/config.toml",
            "./run.sh",
            "../src/a.py",
            "$HOME/.profile",
            "src/ruen/cli.py:42:7",
            "docs/отчёт.md",
            "src/ruen/",
            "app/[slug]/page.tsx",
            "config.toml",
            "отчёт.md",
        ):
            with self.subTest(path):
                self.assertKept(f"открой {path}, пожалуйста", path)
                self.assertKept(f"открой {path}.", path)

    def test_urls_and_flags(self):
        self.assertKept("см. https://ex.com/a?b=1&c=2#d.", "https://ex.com/a?b=1&c=2#d")
        self.assertKept("ссылка (http://localhost:8000/x) тут", "http://localhost:8000/x")
        self.assertKept("флаги --dry-run, -v и --mode=literal.", "--dry-run", "-v", "--mode=literal")

    def test_ordinary_russian_is_not_masked(self):
        for text in (
            "и/или, он/она, км/ч",
            "кто-то из-за чего-либо, т.е. и т.д.",
            "- первый пункт\n- второй пункт",
            "Готово.Дальше идём",
            "10 / 2 и 3-4 дня",
        ):
            with self.subTest(text):
                self.assertKept(text)

    def test_quotes(self):
        text = "кнопка \"Сохранить\", 'Отмена' и «Да, удалить»"
        self.assertKept(text, '"Сохранить"', "'Отмена'", "«Да, удалить»")
        self.assertKept(text, mask_quotes=False)
        self.assertKept("don't трогай it's", mask_quotes=True)

    def test_no_mask_quotes_still_masks_the_rest(self):
        path = r'"C:\Мои документы\a b.txt"'
        self.assertKept(f"«Да» `x` {path} --flag", "`x`", path, "--flag", mask_quotes=False)

    def test_placeholder_lookalike_in_source(self):
        self.assertKept("оставь __KEEP_7__ и `x`", "__KEEP_7__", "`x`")

    def test_unmask_accepts_reordering_and_repeats(self):
        kept = {"__KEEP_0__": "a", "__KEEP_1__": "__KEEP_0__"}
        self.assertEqual(unmask("__KEEP_1__ __KEEP_0__ __KEEP_0__", kept), "__KEEP_0__ a a")

    def test_unmask_rejects_damage(self):
        kept = {"__KEEP_0__": "a", "__KEEP_1__": "b"}
        for text in (
            "__KEEP_0__",
            "__KEEP_0__ __keep_1__",
            "__KEEP_0__ __KEEP_1_",
            "__KEEP_0__ __KEEP_01__",
            "__KEEP_0__ __KEEP_1__ __KEEP_2__",
            "__KEEP_0__ __KEEP_1__ KEEP_1",
        ):
            with self.subTest(text), self.assertRaises(RuenError):
                unmask(text, kept)

    def test_cyrillic_ratio(self):
        self.assertEqual(cyrillic_ratio("Fix the bug __KEEP_0__"), 0)
        self.assertEqual(cyrillic_ratio("123 !"), 0)
        self.assertEqual(cyrillic_ratio("Ёж __KEEP_0__"), 1)


if __name__ == "__main__":
    unittest.main()
