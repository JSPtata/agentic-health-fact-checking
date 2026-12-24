"""One revision round using saved evidence. Original runs remain unchanged."""
import argparse
from copy import deepcopy
import getpass
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_inputs(root, cid, *, review_decisions=("revise",)):
    claims = read(root / "claims-draft.json")["claims"]
    claims = [c for c in claims if c["claim_id"] == cid]
    if len(claims) != 1:
        raise ValueError("Select exactly one saved claim")

    claim = claims[0]
    folder = (
        root / "claims"
        / hashlib.sha256(cid.encode()).hexdigest()[:16]
    )
    paths = [
        root / "state.json",
        root / "claims-draft.json",
        root / "transcript.json",
        folder / "screening-snapshot.json",
        folder / "verification/assessment-draft.json",
        folder / "verification/provenance.json",
    ]

    state, _, transcript, snapshot, draft, provenance = [
        read(p) for p in paths
    ]
    critique = state["calls"]["review/" + cid]["output"]

    if not critique or critique.get("decision") not in review_decisions:
        raise ValueError("Expected a saved review decision of " + " or ".join(review_decisions))

    if draft["claim"] != {
        k: claim[k] for k in ("claim_id", "claim_text")
    }:
        raise ValueError("Draft claim identity mismatch")

    cards = []
    for row in snapshot["claims"]:
        if row["claim"] != claim:
            continue
        for card in row["sources"]:
            sid = "PMID:" + card["source"]["metadata"]["pmid"]
            if sid not in draft["sources"]:
                continue

            source = draft["sources"][sid]
            actual = hashlib.sha256(
                card["source"]["text"].encode()
            ).hexdigest()

            if (
                source["text"] != card["source"]["text"]
                or source["text_sha256"] != actual
            ):
                raise ValueError("Source identity or hash mismatch")
            cards.append(card)

    if len(cards) != len(draft["sources"]) or len({card["source"]["metadata"]["pmid"] for card in cards}) != len(cards):
        raise ValueError("Could not recover every assessed source")

    return (
        claim, transcript, draft, provenance,
        critique, cards, paths,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-run", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--claim-id", required=True)
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    parser.add_argument(
        "--max-new-calls", type=int, choices=(0, 1, 2), default=2
    )
    args = parser.parse_args()

    root = Path(args.from_run).resolve()
    out = Path(args.out_dir).resolve()

    if out.is_relative_to(root) or root.is_relative_to(out):
        parser.error("Use separate, non-nested directories")

    (
        claim, transcript, original, provenance,
        critique, cards, paths,
    ) = load_inputs(root, args.claim_id)

    os.environ["HEALTH_MODEL_BACKEND"] = "gemini"
    os.environ.pop("GOOGLE_API_KEY", None)

    import extract_claims as extraction
    import prepare_assessment_draft as preparer
    import apply_assessment_review as reviews
    import adjudicate_batch as adjudicator
    import run_video
    import gemini_backend
    from verify_claim_agent import exclusive_run

    if (
        adjudicator.assessment_hash(original)
        != provenance["assessment_sha256"]
    ):
        raise ValueError("Original provenance mismatch")

    code_paths = [
        Path(__file__),
        Path(run_video.__file__),
        Path(preparer.__file__),
        Path(reviews.__file__),
        Path(adjudicator.__file__),
        Path(extraction.__file__),
        Path(gemini_backend.__file__),
    ]
    binding = {
        "profile": "bounded-assessment-revision-v1",
        "model": args.model,
        "claim_id": claim["claim_id"],
        "revision_rounds": 1,
        "inputs": {str(p): digest(p) for p in paths},
        "code": {str(p): digest(p) for p in code_paths},
    }

    with exclusive_run(out):
        state_path = out / "state.json"
        state = (
            read(state_path) if state_path.exists()
            else {"calls": {}, "files": {}, "claims": []}
        )

        if state.get("binding", binding) != binding:
            raise ValueError(
                "Revision inputs/code changed; history preserved"
            )

        if not state_path.exists() and any(
            p.name != "run.lock" for p in out.iterdir()
        ):
            raise ValueError("Output folder contains unrelated files")

        state["binding"] = binding
        run_video.write(state_path, state)

        class ContractRunner(run_video.Runner):
            def call(self, key, schema, prompt, validator):
                if key.startswith("review/"):
                    policy = (
                        "REVIEW CONTRACT v2: Review assessment correctness and completeness, "
                        "not whether the video claim has been proven. "
                        "claim_requirements_complete means all material assertions are assessed, "
                        "not that all are supported. "
                        "Insufficient evidence is acceptable when the exact requirement, "
                        "indirectness and limited evidence coverage are explicitly assessed. "
                        "Missing direct supporting evidence is not by itself a drafting error. "
                        "A transcript is a legitimate claim source; its anecdotal nature alone "
                        "does not make extraction unfaithful or invalidate a cautious assessment. "
                        "Check intervention exclusivity, outcome, magnitude, timing and population "
                        "where stated. Request revision for specific missing requirements, "
                        "incorrect interpretation, misquotation, unsupported sufficiency or "
                        "overstated search coverage. Request additional evidence when necessary "
                        "for the declared task. Do not assume a small sample exhausts the literature. "
                        "Review every criterion. Explicitly resolve every original objection "
                        "using its exact problem text when resolved; retain genuinely unresolved "
                        "objections. Never accept solely because the draft says insufficient evidence. "
                        "Do not predetermine the verdict or approval.\n"
                    )
                    prompt = policy + prompt

                return super().call(key, schema, prompt, validator)

        runner = ContractRunner(NS(
            run_dir=str(out),
            transcript=str(root / "transcript.json"),
            video=None,
            max_new_calls=args.max_new_calls,
            model=args.model,
            review_mode="model",
        ))
        runner.ex = extraction
        runner.prep = preparer
        runner.rv = reviews
        runner.adj = adjudicator

        if args.max_new_calls and not os.environ.get(
            "GEMINI_API_KEY", ""
        ).strip():
            os.environ["GEMINI_API_KEY"] = getpass.getpass(
                "Paste your Gemini API key: "
            ).strip()

        run_video.fixed(out / "original-review.json", critique)

        prompt, schema, refs, aliases = preparer.bounded_request(
            claim, cards, len(cards)
        )
        coverage = provenance["coverage"]

        # Revision and review contract v2
        prompt += (
            "\nREVISION CONTRACT: Assess the EXACT original claim using only supplied sources. "
            "Identify every material assertion in the claim. Represent the intervention-to-outcome "
            "relationship as a core criterion. Explicitly assess stated magnitude, timing, population, "
            "comparison and intervention restrictions. Use separate qualifier criteria where needed, "
            "within the existing five-criterion limit. Do not invent absent requirements. "
            "If both a large amount and rapid change are claimed, assess amount and speed separately. "
            "Keep named food restrictions and beverages in scope. "
            "Do not substitute weight for fat or a related diet for the stated diet. "
            "A commentary mentioning an outcome is not direct sufficient experimental evidence. "
            "Base each conclusion on source design, actual measurements and results. "
            "Do not force support, refutation or insufficient evidence. "
            "Scope missing-evidence statements to the supplied sources, not all literature. "
            "The transcript supplies the assertion being checked, not scientific evidence. "
            "Prior criticism is fallible feedback. Correct genuine errors without adopting "
            "incorrect criticism. Distinguish extraction fidelity from evidence adequacy. "
            "Use only supplied quotation IDs. Return the existing schema without approval or verdict.\n"
        )
        prompt += json.dumps({
            "rejected_draft": original,
            "prior_review": critique,
        }, ensure_ascii=False)

        def validate(value):
            draft, facts = preparer.decode_bounded(
                value, claim, refs, aliases, coverage
            )

            existing = {
                o["problem"]
                for o in draft["review"]["unresolved_objections"]
            }

            for objection in critique["unresolved_objections"]:
                if objection["problem"] not in existing:
                    draft["review"]["unresolved_objections"].append(
                        deepcopy(objection)
                    )
                    existing.add(objection["problem"])

            draft["review"]["assessment_sha256"] = (
                adjudicator.assessment_hash(draft)
            )
            return draft, facts

        try:
            print(
                "REVISION: one round; saved evidence only",
                flush=True,
            )
            draft, facts = runner.call(
                "revision/" + claim["claim_id"],
                schema, prompt, validate,
            )

            revised_provenance = deepcopy(provenance)
            revised_provenance.update(
                assessment_sha256=adjudicator.assessment_hash(draft),
                proposed_source_facts=facts,
                revision_method="model",
                rejected_assessment_sha256=(
                    adjudicator.assessment_hash(original)
                ),
            )

            run_video.fixed(out / "assessment-draft.json", draft)
            run_video.fixed(
                out / "provenance.json", revised_provenance
            )

            print(
                "REVIEW: fresh review; approval is not assumed",
                flush=True,
            )
            approved, record = runner.review(
                claim, transcript, draft,
                revised_provenance, coverage,
            )

            run_video.fixed(out / "review-record.json", record)
            run_video.fixed(
                out / "assessment-reviewed.json", approved
            )

            decision = adjudicator.decide(
                approved,
                adjudicator.sha(json.dumps(approved).encode()),
            )
            run_video.fixed(out / "adjudication.json", decision)

            if decision.get("verdict") is None:
                raise run_video.Pending("Adjudication remains blocked")

            print("STATUS: reviewed_assessment_ready")
            print("VERDICT:", decision["verdict"])
            print("ASSESSMENT:", out / "assessment-reviewed.json")
            return 0

        except (
            run_video.Pending, OSError, ValueError, KeyError, TypeError
        ) as error:
            run_video.write(out / "revision-status.json", {
                "status": "paused",
                "verdict": None,
                "reason": str(error),
            })
            print("STATUS: paused; no verdict approved")
            print("REASON:", error)
            return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("STOPPED:", error)
        raise SystemExit(2)
