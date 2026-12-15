# Tests

Tests are organized by responsibility:

- `test_collection.py`: manifest persistence
- `test_preprocessing.py`: ASR/OCR/audio adapter composition
- `test_process_videos.py`: ffmpeg discovery
- `test_claim_extraction.py`: structured LLM contract with a fake client

From the repository root, use a fresh virtual environment to run the package
tests and the scientific workflow tests.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install '.[dev,workflow]'
.venv/bin/python -m pytest -q
.venv/bin/python -m unittest discover -s scientific_revision_v5/tests
```

The tests use fakes and saved evidence. They require no API keys, local models,
media downloads or system FFmpeg binary.
