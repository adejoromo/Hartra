import json
import re
import unittest
from pathlib import Path

from src import db
from src.agent.loop import Reply, ScriptedAgentModel, run_agent
from src.agent.prompts import SYSTEM_PROMPT, language_line
from src.categorize.categorizer import EXPENSE_CATEGORIES, OWNER_ANSWERS
from src.rules import library as lib

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "i18n"
STATIC = ROOT / "src" / "app" / "static"


def load(lang):
    return json.loads((I18N / ("%s.json" % lang)).read_text(encoding="utf-8"))


class StringFileTests(unittest.TestCase):
    def test_translations_have_no_stray_keys_and_cover_every_string_but_the_app_name(self):
        en = load("en")
        for lang in ("yo", "ha"):
            tr = load(lang)
            self.assertEqual(set(tr) - set(en), set(), lang)
            self.assertEqual(set(en) - set(tr), {"app.name"}, lang)  # official name stays as written

    def test_no_string_carries_a_figure_so_amounts_cannot_be_overridden_by_translation(self):
        for lang in ("en", "yo", "ha"):
            for key, value in load(lang).items():
                self.assertNotRegex(value, r"[\d₦]", "%s %s" % (lang, key))

    def test_official_names_stay_in_english_in_the_agent_prompt(self):
        self.assertIn("Nigeria Revenue Service", language_line("yo"))
        self.assertIn("Kwara State Internal Revenue Service", language_line("ha"))

    def test_drafts_are_flagged_for_native_speaker_review(self):
        for lang in ("en", "yo", "ha"):
            self.assertIn("banner.draft_translation", load(lang))
        self.assertTrue((ROOT / "docs" / "language_review.md").exists())

    def test_every_key_the_screens_use_exists_in_english(self):
        en = load("en")
        used = set()
        for name in ("index.html", "auditor.html", "app.js"):
            text = (STATIC / name).read_text(encoding="utf-8")
            used |= set(re.findall(r'data-i="([\w.]+)"', text))
            used |= set(re.findall(r'\bt\("([\w.]+)"\)', text))
            used |= set(re.findall(r'money\("([\w.]+)"', text))
        js = (STATIC / "app.js").read_text(encoding="utf-8")
        used |= set(re.findall(r'"(state\.[a-z]+|issue\.[a-z_]+)"', js))
        used |= {"answer." + a for a in OWNER_ANSWERS}
        used |= {"cat." + c for c in EXPENSE_CATEGORIES}
        used |= {"cat.sale", "cat.personal", "cat.supplier_payment", "cat.ask_owner"}
        used.discard("")
        self.assertEqual(sorted(k for k in used if k not in en), [])

    def test_backend_labels_have_keys_for_each_value_the_api_can_send(self):
        en = load("en")
        for issue in ("needs an owner answer", "no receipt above the receipt limit",
                      "cash entry with no third-party record"):
            self.assertIn(issue, (STATIC / "app.js").read_text(encoding="utf-8"))
        for state in ("state.qualifies", "state.not", "state.confirm"):
            self.assertIn(state, en)


class AgentLanguageTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.init_db(self.conn)
        lib.load_rules(self.conn)

    def tearDown(self):
        self.conn.close()

    def run_in(self, lang):
        model = ScriptedAgentModel([Reply("end_turn", [{"type": "text", "text": "ok"}])])
        run_agent(self.conn, model, lang=lang)
        return model.systems[0]

    def test_english_prompt_is_unchanged(self):
        self.assertEqual(self.run_in("en"), SYSTEM_PROMPT)

    def test_yoruba_and_hausa_add_the_language_rules(self):
        for lang, name in (("yo", "Yoruba"), ("ha", "Hausa")):
            system = self.run_in(lang)
            self.assertIn("Write your whole reply in %s" % name, system)
            self.assertIn("exactly as the tools returned them", system)
            self.assertIn("citations", system)
            self.assertIn("in English", system)

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(language_line("xx"), "")


if __name__ == "__main__":
    unittest.main()
