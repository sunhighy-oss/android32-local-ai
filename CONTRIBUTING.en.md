# Contributing to Android32 Local AI

[English README](README.en.md) · [Release notes](docs/RELEASE_NOTES.en.md)

## Report a reproducible problem

Open an [issue](https://github.com/sunhighy-oss/android32-local-ai/issues) with the version/tag or commit, operating system, relevant runtime/tool versions, exact command, expected behavior and actual output. Provide the smallest synthetic or redacted example that reproduces it.

For Android work, include Android API level and ABI when relevant; omit device identifiers. Keep private configurations, credentials, user recordings, personal libraries, books, browser profiles, database exports and signing material out of public reports.

## Make a focused change

Use a branch and a pull request. Explain the behavior changed, the reason and the validation performed. Preserve source provenance, raw observations, explicit unknown states and existing version tags. A tool response or passing structure check does not establish real-device success or factual correctness.

For documentation changes, verify that relative links resolve and that commands and options exist in the checked-in code. For behavior changes, add a small regression case when it can expose the problem; distinguish simulated tests from actual hardware/model acceptance.

## Available checks

Run these from the repository root with the prerequisites described in the README:

```sh
python3 tools/check_source.py
python3 -m unittest discover -s compat/vivo-y51a/tests -p test_tts_response.py
python3 -m unittest discover -s compat/vivo-y51a/tests -p test_hebrew_translation.py
```

These commands are checks, not permission to download models, provision a phone or run an installer. Builds and device acceptance are separate steps described by the project guides.

## Licensing and materials

Application and project-owned tooling are covered by [Apache-2.0](LICENSE). The separate Termux API compatibility bridge is GPL-3.0; do not remove its COPYING or notices. Models, TFLite resources and optional TTS components have separate terms. See [third-party scope](docs/THIRD_PARTY.md) (Chinese).

Keep applicable copyright and attribution notices. New third-party media need a traceable source, author, license and description of processing; code and media licenses may differ. Use synthetic fixtures rather than private or ambiguously licensed examples.

## Release changes

Describe release-facing changes in the English release notes and keep the original-language documentation consistent where applicable. Existing tags and previously published binaries/source archives must not be silently replaced. Refer to the release guide for the current project's release status.
