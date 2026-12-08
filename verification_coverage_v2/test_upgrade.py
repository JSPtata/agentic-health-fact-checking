#!/usr/bin/env python3
"""Offline unit tests for the evidence coverage v2 upgrade; no model calls."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("cov_apply", HERE / "apply_upgrade.py")
apply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply)

# The fixture copies the audited structure of the relevant current functions;
# the patcher additionally refuses unknown code structure on the user's machine.
FIXTURE = r'''import json
from pathlib import Path

def claim_requirements(claim):
    text = claim["claim_text"]
    rows = [{"requirement_id":"R1","role":"core","kind":"whole_claim", "wording":text,"source_quote":text}]
    def add(kind, quote, wording):
        rows.append({"requirement_id":"R"+str(len(rows)+1),"role":"qualifier","kind":kind,"wording":wording,"source_quote":quote})
    patterns = [
        (
            "generality",
            r"\b(?:always|never|everyone|everybody|all adults)\b",
            "Assess the stated recommendation strength or generality: ",
        ),
    ]
    for kind, pattern, prefix in patterns:
        seen = set()
        for match in __import__("re").finditer(pattern,text,__import__("re").I):
            quote = match.group()
            if quote.casefold() not in seen:
                add(kind,quote,prefix+quote)
                seen.add(quote.casefold())
    return rows

def _evidence_priority(card):
    return {"candidate_match":0,"partial_match":1,"unclear":2,"likely_unrelated":3}.get(card.get("label"),2)

def _appraisal_limits():
    return 8192,1536

def bounded_request(claim, cards, maximum):
    from local_quote_backend import quote_anchors
    # Compact biomedical appraisal v3
    prompt = "Assess the claim. "
    priority = _evidence_priority
    requirements = claim_requirements(claim)
    def make(chosen):
        docs, refs, aliases = {}, {}, {}
        for index, card in enumerate(chosen, 1):
            alias = "D" + str(index)
            aliases[alias] = card
            anchors = quote_anchors(card["source"]["text"])
            docs[alias] = {"title":card["source"]["metadata"]["title"], "abstract":{}}
            for qid,text in anchors.items():
                key = alias + "-" + qid
                docs[alias]["abstract"][key] = text
                refs[key]=(alias,text)
        schema={"type":"object", "properties":{"criteria": {"minItems":len(requirements)}}, "required":["criteria"]}
        actual=prompt+json.dumps({"requirements": requirements,"sources":docs})
        return actual,schema,refs,aliases
    context_limit, output_limit = _appraisal_limits()
    chosen = []
    for card in sorted(cards, key=priority):
        if card.get("label") == "likely_unrelated":
            continue
        if len(chosen) >= maximum:
            break
        candidate = make(chosen + [card])
        size = len(candidate[0].encode()) + len(json.dumps(candidate[1], separators=(",", ":")).encode())
        if size + output_limit + 512 <= context_limit:
            chosen.append(card)
    if not chosen:
        raise ValueError("No complete abstract fits the bounded local request; no source truncated")
    return make(chosen)

def bounded_snapshot_draft(snapshot_path, claim, directory, settings):
    folder = Path(directory).resolve()
    rows = {claim["claim_id"]: {"sources": []}}
    snapshot_hash="abc"
    binding = {"snapshot_sha256": snapshot_hash, "claim": claim,
               "source_limit": settings["source_limit"]}
    with exclusive_run(folder):
        state_path = folder / "state.json"
        prompt, schema, refs, aliases = bounded_request(claim, row["sources"], settings["source_limit"])
        selected = {c["source_id"] for c in aliases.values()}
        selection = [{"source_id": c["source_id"]} for c in row["sources"]]
        coverage = f"Bounded assessment of {len(selected)}/{len(selection)} available abstracts; all other sources remain unassessed in this draft. No full-text or exhaustive-search appraisal."
'''

class CoverageUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patched = apply.patch(FIXTURE)
        local_q = types.ModuleType("local_quote_backend")
        local_q.quote_anchors = lambda s: {"Q1": s}
        sys.modules["local_quote_backend"] = local_q
        cls.ns = {}
        exec(compile(cls.patched, "<fixture>", "exec"), cls.ns)
        cls.claim = {"claim_id":"test1", "claim_text":"Always stretch after waking up to boost circulation."}

    def test_patch_compiles_is_idempotent(self):
        self.assertEqual(self.patched, apply.patch(self.patched))
        self.assertIn("Evidence coverage v2", self.patched)

    def test_event_timing_is_explicit_criterion(self):
        requirements=self.ns["claim_requirements"](self.claim)
        self.assertEqual([x["kind"] for x in requirements], ["whole_claim", "event_timing", "generality"])
        self.assertEqual(requirements[1]["source_quote"].lower(), "after waking up")

    def test_screened_sources_audited_when_explicit(self):
        cards=self.cards(1200)
        default=self.ns["bounded_request"](self.claim, cards, 3)
        audited=self.ns["bounded_request"](self.claim, cards, 3, include_screened_out=True)
        self.assertEqual(len(default[3]),1)
        self.assertEqual(len(audited[3]),3)
        self.assertEqual([a["source"]["metadata"]["pmid"] for a in audited[3].values()], ["1","2","3"])
        self.assertIn("A"*1200,audited[0])
        self.assertIn("B"*1200,audited[0])
        self.assertIn("C"*1200,audited[0])

    def test_large_evidence_budget_fails_closed(self):
        cards=self.cards(25000)
        with self.assertRaisesRegex(ValueError, "No complete abstract fits"):
            self.ns["bounded_request"](self.claim, cards, 3, include_screened_out=True)

    def test_warning_audit_flags_previous_failure(self):
        spec = importlib.util.spec_from_file_location("cov_audit", HERE / "audit_draft.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        draft={
            "claim":{"claim_id":"fitness-02-c001","claim_text":"Always stretch after waking up to boost circulation"},
            "criteria":[{"criterion_id":"C1","role":"core","applicability":"direct",
                         "wording":"Assess after waking up", "rationale":"limited to non-"}],
            "sources":{"PMID:1":{"text":"passive stretching improves femoral blood flow by 30%."}},
            "evidence_gaps":["No evidence for boost circulation"],
            "review":{"method":"model", "decision":"revise"},
            "summary":"Assessment (34 words).", "proposed_verdict":None,
        }
        codes={w["code"] for w in module.audit(draft)["warnings"]}
        self.assertTrue({"POSSIBLY_CLIPPED_RATIONALE", "POSSIBLE_OVERBROAD_EVIDENCE_GAP",
                         "EVENT_TIMING_NOT_SEPARATE", "INDEPENDENT_REVIEW_REQUIRED"} <= codes)

    def test_refuses_incompatible_version(self):
        with self.assertRaisesRegex(ValueError,"marker"):
            apply.patch(FIXTURE.replace("Compact biomedical appraisal v3", "legacy marker"))
        with self.assertRaisesRegex(ValueError,"Patch anchor"):
            apply.patch(FIXTURE.replace('if card.get("label") == "likely_unrelated":', "if False:"))

    @staticmethod
    def cards(n):
        return [{"source_id":f"S{i}", "label": label,
                 "source":{"text":chr(65+i)*n,
                           "metadata":{"title":f"Study {i}","pmid":str(i+1)}}}
                for i,label in enumerate(["candidate_match", "likely_unrelated", "likely_unrelated"])]

if __name__ == "__main__":
    unittest.main()
