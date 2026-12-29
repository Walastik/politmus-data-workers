import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://unused:unused@localhost:1/unused")

import lab
from official_positions import OfficialSnapshot, Prompts as PositionPrompts
from bill_classifier import Prompts as BillPrompts
from services.bill_classification import BillSnapshot
from services.official_positions import SourceText

SUMMARY = "This bill increases funding for rural hospitals."
PAGE = "Issues\n\nI will fight for more funding for rural hospitals in our state."


def bill_answer(direction="increase", citation=SUMMARY):
    return (
        '{"tldr": "More money for rural hospitals.", "eli5": "Small-town hospitals get more money.", '
        '"intents": [{"citation": "%s", "target": "Rural Hospitals", "mechanism": "funding", '
        '"direction": "%s", "magnitude": "high", "relation": "core", "legal_force": "binding", '
        '"rationale": "It adds money."}]}' % (citation, direction)
    )


def page_answer(quote):
    return (
        '{"positions": [{"issue_label": "Issues", "evidence_quote": "%s", "target_name": "Rural Hospitals", '
        '"mechanism": "funding", "direction": "increase", "stance": "supports", "emphasis": "high", '
        '"scope": "local", "policy_area": "Health", "summary": "Wants more funding."}]}' % quote
    )


INPUTS = {
    "bills": [BillSnapshot("119-hr-1", title="Rural Hospitals Act", summary=SUMMARY)],
    "officials": [(
        OfficialSnapshot("A1", "Ann Example", "Democratic", "IL", None, "Senator", None),
        [SourceText("https://a.example/issues", PAGE)],
    )],
    "vocabulary": [],
}
QUOTE = "I will fight for more funding for rural hospitals in our state."


def fake_chat(bill, page):
    def make_chat(model, timer):
        def chat(messages, schema):
            timer({"prompt_eval_count": 100, "eval_count": 50, "eval_duration": 5_000_000_000})
            answer = bill if "intents" in schema["properties"] else page
            if isinstance(answer, Exception):
                raise answer
            return answer

        return chat

    return make_chat


def run(model, bill, page):
    return lab.run_model(
        model, INPUTS, BillPrompts("p"), PositionPrompts("p", "p"), fake_chat(bill, page), 1, log=lambda _: None
    )


class CompareTests(unittest.TestCase):
    def test_results_carry_answers_rejections_and_speed(self):
        result = run("a", bill_answer(), page_answer("Words that are not on the page."))
        self.assertEqual(result["bills"]["119-hr-1"]["items"]["Rural Hospitals / funding"]["direction"], "increase")
        total = lab.summarize_model(result)
        self.assertEqual((total["kept"], total["rejected"], total["rejected_pct"]), (1, 1, 50.0))
        self.assertEqual(total["tokens_per_second"], 10.0)

    def test_a_failed_item_does_not_stop_the_model(self):
        result = run("a", TimeoutError("too slow"), page_answer(QUOTE))
        self.assertIn("too slow", result["bills"]["119-hr-1"]["error"])
        self.assertEqual(len(result["officials"]["A1"]["items"]), 1)
        self.assertEqual(lab.summarize_model(result)["failed"], 1)

    def test_report_counts_opposite_directions_against_the_first_model(self):
        report = lab.render_comparison([
            run("base", bill_answer("increase"), page_answer(QUOTE)),
            run("other", bill_answer("decrease"), page_answer(QUOTE)),
        ])
        row = next(line for line in report.splitlines() if line.startswith("| other"))
        self.assertTrue(row.endswith("| 2 | 1 |"), row)
        self.assertIn("### 119-hr-1: Rural Hospitals Act", report)

    def test_report_shows_labels_cut_by_the_limit(self):
        base, other = run("base", bill_answer(), page_answer(QUOTE)), run("other", bill_answer(), page_answer(QUOTE))
        other["bills"]["119-hr-1"]["cut"] = 12
        report = lab.render_comparison([base, other])
        row = next(line for line in report.splitlines() if line.startswith("| other"))
        self.assertIn("| 2 | 12 | 0 (0.0%) |", row)
        self.assertIn("- Labels: 1 kept, 12 cut", report)

    def test_report_shows_failures(self):
        report = lab.render_comparison([
            run("base", bill_answer(), page_answer(QUOTE)),
            run("other", TimeoutError("too slow"), page_answer(QUOTE)),
        ])
        self.assertIn("- FAILED: TimeoutError: too slow", report)

    def test_one_model_is_refused(self):
        with self.assertRaises(SystemExit):
            lab.compare({}, SimpleNamespace(model=["a", "a"]))

    def test_comparison_is_saved_where_report_does_not_look(self):
        calls = []
        client = SimpleNamespace(generate=lambda **kwargs: calls.append((kwargs["model"], kwargs["keep_alive"])))
        args = SimpleNamespace(model=["a", "b"], pages=2, concurrency=1, timeout=900)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(lab, "RUNS_DIR", Path(tmp)), \
                mock.patch.object(lab, "load_compare_inputs", return_value=INPUTS), \
                mock.patch("bill_classifier.load_local_prompts", return_value=BillPrompts("p")), \
                mock.patch("official_positions.load_local_prompts", return_value=PositionPrompts("p", "p")), \
                mock.patch("bill_classifier.LOCK_PATH", f"{tmp}/bills.lock"), \
                mock.patch("official_positions.run_lock", return_value=mock.MagicMock()), \
                mock.patch("services.llm_runtime.make_ollama_client", return_value=client), \
                mock.patch("services.llm_runtime.make_chat_fn",
                           side_effect=lambda model, *a, on_response, **k: fake_chat(bill_answer(), page_answer(QUOTE))(model, on_response)), \
                mock.patch("builtins.print"):
            self.assertEqual(lab.compare({}, args), 0)
            self.assertEqual(len(list(Path(tmp).glob("*-compare/comparison.md"))), 1)
            self.assertEqual(list(Path(tmp).glob("*/snapshot.json")), [])
        self.assertEqual(calls, [("a", "30m"), ("a", 0), ("b", "30m"), ("b", 0)])


if __name__ == "__main__":
    unittest.main()
