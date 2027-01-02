# Android32 Local AI — English Release Notes

[English README](../README.en.md) · [Documentation index](README.en.md)

## Repository status as of 2027-01-02

No version tags or GitHub Releases were present at review time.

Independent ARMv7 / Android 5 assistant source snapshot, including PCM/Vosk interfaces, device checks, profile generation and Y51A-specific compatibility tooling. No version tag or GitHub Release was present at the documentation review.

This is an English documentation update on the default branch. It does not introduce a new application build, move a version tag, replace existing release assets, or claim fresh hardware/model validation. Existing tagged source archives may predate these English pages; read the default-branch documentation for this language update.


## Validation scope

The original Y51A deployment and the exported source snapshot are different validation scopes. Other devices, non-NEON processors, clean installations, long-running use and every translation direction require their own checks. A small model may be slow and may answer incorrectly.

No complete installable phone image, model bundle, native runtime or engine APK is supplied. Resource fetching and native builds are explicit developer actions. Original-device feedback is not a universal performance or compatibility claim.

## Distribution and license

Application and project-owned tooling are covered by [Apache-2.0](../LICENSE). The separate Termux API compatibility bridge is GPL-3.0; do not remove its COPYING or notices. Models, TFLite resources and optional TTS components have separate terms. See [third-party scope](../docs/THIRD_PARTY.md) (Chinese).

## Preparing a future release

1. Identify the exact commit and intended version. Describe actual changes, prerequisites, known limitations and migration or signing implications.
2. Run the available checks, review their scope and record the actual results:

```sh
python3 tools/check_source.py
python3 -m unittest discover -s compat/vivo-y51a/tests -p test_tts_response.py
python3 -m unittest discover -s compat/vivo-y51a/tests -p test_hebrew_translation.py
```

3. Check source provenance and the licenses of any newly included dependencies or media. Exclude private data, signing keys, model caches and unreviewed artifacts.
4. If the project has a build, build from the intended source and check the artifact and signature separately. Do not describe an untested device or model as verified.
5. Create a new immutable tag and a release description for that version. Upload only reviewed artifacts, with checksums when applicable. Keep prior tags and release assets intact.
6. Update language links and release notes with real URLs after publication. A documentation-only repository needs an implementation before it can announce a runnable software release.
