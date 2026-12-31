# Contributing to ai-support-agent

Thanks for your interest! This project is intentionally dependency-free
(Python 3.10+ standard library only) so it runs anywhere in seconds.

## Development setup

```bash
git clone <your-fork-url>
cd ai-support-agent
python3 -m ai_support_agent demo          # smoke test on fictional demo data
python3 -m unittest discover -s tests -v
```

No virtualenv or package installation is required. If you prefer an
editable install: `pip install -e .`

## Guidelines

- Keep the zero-dependency rule: standard library only.
- Every behaviour change needs a test in `tests/`; the suite must stay green.
- Domain logic belongs in its own module in `ai_support_agent/`; the API and CLI
  layers stay thin wrappers over it.
- Raise the typed errors from `ai_support_agent/errors.py` so HTTP status mapping
  stays consistent.
- Demo/sample data must be clearly fictional (use `.example` emails).

## Pull requests

1. Fork, create a feature branch, and make your change.
2. Run the full test suite and the demo command.
3. Describe *why* the change is needed, not just what changed.
