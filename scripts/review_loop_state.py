"""Persistent review-action bookkeeping; no external tool calls."""

from copy import deepcopy
import hashlib
import json

from review_feedback_router import Route, route_review


def feedback_hash(review):
    raw = json.dumps(
        review,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(raw.encode()).hexdigest()


class ReviewJournal:

    def __init__(self, actions, save):
        self.actions = actions
        self.save = save

        if not isinstance(actions, list):
            raise ValueError("Invalid action history")

        seen = set()
        active = 0

        for item in actions:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("request_hash"), str)
                or not item["request_hash"]
                or item["request_hash"] in seen
                or item.get("action") not in ("revise", "retrieve")
                or item.get("status") not in ("started", "completed")
                or not isinstance(item.get("feedback_hash"), str)
                or not isinstance(item.get("reason"), str)
            ):
                raise ValueError("Invalid review action history")

            seen.add(item["request_hash"])

            if item["status"] == "started":
                active += 1

                if item.get("result_ref") is not None:
                    raise ValueError("Started action has a result")

            elif (
                not isinstance(item.get("result_ref"), str)
                or not item["result_ref"]
            ):
                raise ValueError("Completed action has no result reference")

        if active > 1:
            raise ValueError("Multiple unfinished actions")

    def find(self, request_hash):
        return next(
            (
                a for a in self.actions
                if a["request_hash"] == request_hash
            ),
            None,
        )

    def route(self, request_hash, review):

        if not isinstance(request_hash, str) or not request_hash:
            raise ValueError("Missing request hash")

        proposed = route_review(
            review,
            revisions_used=sum(
                a["action"] == "revise" for a in self.actions
            ),
            retrieval_rounds_used=sum(
                a["action"] == "retrieve" for a in self.actions
            ),
        )

        previous = self.find(request_hash)

        if previous is not None:

            if previous["feedback_hash"] != feedback_hash(review):
                raise ValueError(
                    "Review feedback changed for existing action"
                )

            if previous["status"] == "started":
                return Route(
                    previous["action"],
                    previous["reason"]
                )

            return Route(
                "pause",
                "review_action_already_completed"
            )

        if any(
            a["status"] == "started"
            for a in self.actions
        ):
            return Route("pause", "unfinished_review_action")

        return proposed

    def reserve(self, request_hash, review):

        route = self.route(request_hash, review)

        if route.action not in ("revise", "retrieve"):
            raise ValueError(
                "Cannot reserve action: " + route.reason
            )

        previous = self.find(request_hash)

        if previous is not None:
            self.save()
            return deepcopy(previous)

        entry = {
            "request_hash": request_hash,
            "feedback_hash": feedback_hash(review),
            "action": route.action,
            "reason": route.reason,
            "status": "started",
            "result_ref": None,
        }

        self.actions.append(entry)

        # Persist before executing any external action.
        self.save()

        return deepcopy(entry)

    def complete(self, request_hash, result_ref):

        if not isinstance(result_ref, str) or not result_ref.strip():
            raise ValueError("Missing result reference")

        entry = self.find(request_hash)

        if entry is None:
            raise ValueError("Unknown review action")

        if (
            entry["status"] == "completed"
            and entry["result_ref"] != result_ref
        ):
            raise ValueError("Completed action result changed")

        entry["status"] = "completed"
        entry["result_ref"] = result_ref

        self.save()

        return deepcopy(entry)