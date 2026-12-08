"""Offline checks of the patch mechanism, no external models needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_upgrade import upgrade

EXAMPLE = '''def bounded_request(claim, cards, maximum):
    from local_quote_backend import quote_anchors
    prompt = (
        "Original full prompt, or user's already shortened local draft."
    )
    priority = _evidence_priority
    def make(chosen):
        string = {"type": "string"}
        quotes = {}
        def obj(props):
            return props
        fact = obj({k: string for k in ("design", "population", "intervention_comparator", "outcomes", "results", "limitations")})
        enum = lambda *choices: {}
        criterion = obj({
            "requirement_id": enum("R1"),
            "conclusion": enum("supported", "refuted", "mixed", "insufficient_evidence"),
            "applicability": enum("direct", "indirect", "unclear"),
            "evidence_strength": enum("sufficient", "limited"), "rationale": string,
            "quote_ids": {},
        })
        schema = obj({"facts": {}, "criteria": {},
                      "summary": string, "evidence_gaps": {"type": "array", "items": string, "maxItems": 5}})
        return schema
    return make(cards)

def bounded_snapshot_draft(snapshot_path, claim, directory, settings):
    if True:
        output_limit = min(4096, context_limit - prior_tokens - 512)
        if True:
            event["response_file"] = filename
            count = raw.get("prompt_eval_count")
'''


class TestUpgrade(unittest.TestCase):
    def test_upgrade_is_compilable_and_idempotent(self):
        text = upgrade(EXAMPLE)
        compile(text, '<upgraded>', 'exec')
        self.assertEqual(text, upgrade(text))
        self.assertIn('maxLength', text)
        self.assertIn('else 2048', text)
        self.assertIn('min(retry_cap, context_limit', text)
        self.assertIn('VERIFICATION_METRICS', text)
        self.assertIn('actual measured outcomes', text)

    def test_changes_not_applied_to_drifted_source(self):
        text = EXAMPLE.replace('output_limit = min(4096, context_limit - prior_tokens - 512)', 'output_limit = 1536')
        with self.assertRaises(ValueError):
            upgrade(text)


if __name__ == '__main__':
    unittest.main()
