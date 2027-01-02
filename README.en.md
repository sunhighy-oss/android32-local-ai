# Android32 Local AI

[简体中文 / Original README](README.md) · **English** · [Release notes](docs/RELEASE_NOTES.en.md) · [Contributing](CONTRIBUTING.en.md)

A development base for local AI assistants on 32-bit Android. It was extracted from deployment work on a vivo Y51A running Android 5.1.1 / API 22 with an ARMv7 user space and approximately 2 GB of RAM.

## What is included

- Python assistant backend and Android frontend.
- PCM capture and Vosk speech-recognition interfaces with user review before sending text.
- Local music indexing, OCR, document reading and lightweight object detection.
- Device-specific native-runtime, Termux API and optional Chinese TTS compatibility sources.

## Requirements

For the initial host checks, use Python 3 and ADB with an authorized USB device. Native builds additionally need the JDK, Android SDK and explicitly prepared resources described in the build guide. The phone needs a compatible existing Android 5 / ARMv7 environment; modern Termux packages cannot simply be assumed compatible.

## Quick start

Run commands from the repository root, after preparing the prerequisites:

```sh
adb devices -l
python3 scripts/check-device-environment.py --serial YOUR_DEVICE_SERIAL
python3 tools/check_source.py
```

## Usage and behavior

The device inspection command is read-only and writes its report to ignored `device-results/`. Review reports before sharing them. Start with one function rather than enabling every model and service at once.

For the phone-side layout and profile generator, follow [Quick start](docs/QUICKSTART.md) (Chinese). The documented Y51A frontend expects the source under `~/phone-assistant-y51a/phone-assistant/`. The generator refuses to overwrite an existing configuration and initially disables speech output, continuous wake listening and automatic LLM startup.

For a 64-bit Android environment, start with the separate [standard phone assistant](https://github.com/sunhighy-oss/phone-assistant). Choose by the actual Android ABI and environment, not only the processor's marketing name or RAM capacity.

## Validation and limitations

The original Y51A deployment and the exported source snapshot are different validation scopes. Other devices, non-NEON processors, clean installations, long-running use and every translation direction require their own checks. A small model may be slow and may answer incorrectly.

No complete installable phone image, model bundle, native runtime or engine APK is supplied. Resource fetching and native builds are explicit developer actions. Original-device feedback is not a universal performance or compatibility claim.

The English documentation was reviewed against the public default-branch snapshot on **2027-01-02**. A previously recorded validation result applies to the snapshot and environment described by its original report; this translation does not claim new device, model or media acceptance.

## License and distribution

Application and project-owned tooling are covered by [Apache-2.0](LICENSE). The separate Termux API compatibility bridge is GPL-3.0; do not remove its COPYING or notices. Models, TFLite resources and optional TTS components have separate terms. See [third-party scope](docs/THIRD_PARTY.md) (Chinese).

## Documentation and help

- [English documentation index](docs/README.en.md)
- [Release notes and release procedure](docs/RELEASE_NOTES.en.md)
- [Contribution and issue-reporting guide](CONTRIBUTING.en.md)
- [Repository issues](https://github.com/sunhighy-oss/android32-local-ai/issues)

Original Chinese technical reports remain available through the documentation index. Language links do not imply that every historical report has been translated.
