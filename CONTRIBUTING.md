# Contributing to AMPilot

Start with the [local setup](README.md#quick-start). For a small fix, open a pull request against `main`. For changes that affect the research workflow, describe the user problem in an issue first so others can review the proposed behavior.

## Reproduce the problem

Use a fresh browser profile, the bundled examples or a synthetic test case. Include the expected and observed behavior, interface language, browser, operating system and commit. For layout problems, include the viewport width and color scheme.

Keep credentials, private conversations, personal details and uploaded files out of issues and pull requests. A public issue is visible to everyone. Report suspected vulnerabilities privately to the maintainers using the maintainer contact details on the [team wiki](https://2026.igem.wiki/xjtlu-software/).

## Make a focused change

- Cover the path a user takes, including what happens after a reload or retry when relevant.
- For interface changes, check English and Chinese, light and dark themes, and a narrow viewport.
- For scientific claims, link the method and record the uncertainty. Distinguish published measurements from model estimates.
- Keep large model files outside Git. Use the [asset manifest](ops/assets.json) to check local assets.

## Check your work

Use the virtual environment created in the README. The test runtime below is separate from the normal workspace.

```bash
python -m pip install '.[dev]'
AEGIS_RUNTIME_ROOT=.amp_runtime_test python -m pytest tests packages/amp-select/tests -q
python ops/lint.py
npm test
npm run typecheck
npm run build
```

For documentation changes, run the focused checks as well.

```bash
python -m pytest -q tests/ops/test_the_readme_is_checked_like_everything_else.py \
  tests/ops/test_the_wiki_drafts_quote_the_measurements.py
```

In the pull request, summarize the behavior change and list the checks you ran. Note any skipped checks or dependencies you could not exercise. For an interface change, attach a screenshot using public or synthetic content.
