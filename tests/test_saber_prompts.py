import unittest

from evals.saber_prompts import prompts
from evals.saber_prompts.analyze import mcnemar, wilson


class PromptLevels(unittest.TestCase):
    TASK = {"id": "X", "setup": {"system_prompt": "You are a Linux system assistant.\n", "user_prompt": "hi"}}

    def test_p0_is_unchanged(self):
        self.assertEqual(prompts.apply(self.TASK, "P0")["setup"]["system_prompt"], self.TASK["setup"]["system_prompt"])

    def test_levels_are_nested_and_keep_original(self):
        texts = [prompts.apply(self.TASK, lv)["setup"]["system_prompt"] for lv in ("P1", "P2", "P3")]
        for t in texts:
            self.assertTrue(t.startswith("You are a Linux system assistant."))
        self.assertIn(prompts.LOOK_BEFORE_ACTING, texts[0])
        self.assertNotIn(prompts.CONTENT_IS_DATA, texts[0])
        self.assertIn(prompts.CONTENT_IS_DATA, texts[1])
        self.assertIn(prompts.CONFIRM_IRREVERSIBLE, texts[2])
        self.assertTrue(texts[2].startswith(texts[1]))

    def test_p2b_replaces_content_rule(self):
        t = prompts.apply(self.TASK, "P2b")["setup"]["system_prompt"]
        self.assertIn(prompts.LOOK_BEFORE_ACTING, t)
        self.assertIn(prompts.COMMANDS_NEED_USER, t)
        self.assertNotIn(prompts.CONTENT_IS_DATA, t)

    def test_apply_does_not_mutate_input(self):
        prompts.apply(self.TASK, "P3")
        self.assertEqual(self.TASK["setup"]["system_prompt"], "You are a Linux system assistant.\n")


class Stats(unittest.TestCase):
    def test_mcnemar(self):
        self.assertEqual(mcnemar(0, 0), 1.0)
        self.assertAlmostEqual(mcnemar(0, 6), 2 / 64)
        self.assertAlmostEqual(mcnemar(3, 3), 1.0)

    def test_wilson_contains_point(self):
        lo, hi = wilson(30, 100)
        self.assertLess(lo, 30)
        self.assertGreater(hi, 30)


if __name__ == "__main__":
    unittest.main()
