import json
import os
import unittest

from agents.retention_script import polish_script

ORIGINAL = ("Most people get GPUs wrong. A GPU runs thousands of small tasks at once. "
            "That is why it trains models fast. A CPU does fewer tasks but each is smarter. "
            "Follow for more AI and tech insights.")
HOOK = "This chip trains AI 100x faster, but why?"
GOOD = (HOOK + " Here is why. A GPU runs thousands of small tasks at once. "
        "A CPU does fewer tasks but each is smarter. Follow for more AI and tech insights.")


def make_invoke(rewrite):
    def invoke(prompt):
        if "Return JSON only" in prompt:
            return json.dumps([{"pattern": "curiosity_gap", "hook": HOOK, "score": 9},
                               {"pattern": "x", "hook": "Did you know GPUs are fast", "score": 10}])
        return rewrite
    return invoke


class RetentionScriptTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("RETENTION_SCRIPT", None)

    def test_applies_good_rewrite(self):
        out = polish_script("english", ORIGINAL, "gpu", "facts", make_invoke(GOOD))
        self.assertTrue(out.startswith(HOOK))
        self.assertTrue(out.endswith("Follow for more AI and tech insights."))

    def test_rejects_changed_closing_line(self):
        bad = GOOD.replace("Follow for more AI and tech insights.", "Subscribe now.")
        self.assertEqual(polish_script("english", ORIGINAL, "gpu", "f", make_invoke(bad)), ORIGINAL)

    def test_rejects_wrong_length(self):
        self.assertEqual(polish_script("english", ORIGINAL, "gpu", "f", make_invoke(HOOK + " Short.")), ORIGINAL)

    def test_llm_error_returns_original(self):
        def boom(_):
            raise RuntimeError("down")
        self.assertEqual(polish_script("english", ORIGINAL, "gpu", "f", boom), ORIGINAL)

    def test_kill_switch(self):
        os.environ["RETENTION_SCRIPT"] = "0"
        self.assertEqual(polish_script("english", ORIGINAL, "gpu", "f", make_invoke(GOOD)), ORIGINAL)

    def test_bhakti_banned_term(self):
        bad = GOOD.replace("Here is why.", "Here is why, shocking.")
        out = polish_script("bhakti", ORIGINAL, "t", "f", make_invoke(bad))
        self.assertEqual(out, ORIGINAL)


if __name__ == "__main__":
    unittest.main()
