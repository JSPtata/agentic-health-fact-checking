import os
import sys
import unittest

from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "scripts")
)

import run_video


class TestReviewCLI(unittest.TestCase):

    def check_flag(self, enabled):

        with TemporaryDirectory() as folder:

            folder = Path(folder)
            transcript = folder / "input.json"
            transcript.write_text("{}")

            arguments = [
                "run_video.py",
                "--transcript", str(transcript),
                "--run-dir", str(folder / "run"),
                "--backend", "ollama",
                "--max-new-calls", "0"
            ]

            if enabled:
                arguments.append("--auto-revise")

            with patch.object(sys, "argv", arguments), \
                 patch.dict(os.environ), \
                 patch.object(run_video, "Runner") as runner, \
                 patch(
                     "verify_claim_agent.exclusive_run",
                     return_value=nullcontext()
                 ):

                run_video.main()

                args = runner.call_args.args[0]

                self.assertIs(
                    args.auto_revise,
                    enabled
                )

    def test_auto_revision_disabled_by_default(self):
        self.check_flag(False)

    def test_auto_revision_enabled_explicitly(self):
        self.check_flag(True)


if __name__ == "__main__":
    unittest.main()