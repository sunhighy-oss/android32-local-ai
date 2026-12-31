# Y51A Termux API limited compatibility build

This is a local compatibility subset, not an official Termux:API release. Sources are based on https://github.com/termux/termux-api/tree/v0.47 (TextToSpeechAPI, MediaPlayerAPI, MicRecorderAPI, ResultReturner, TermuxApiLogger). Upstream copyright and license apply; see upstream README and source headers. The custom receiver exposes only these APIs; other APIs are unsupported. API22, target22, same upstream public development signer, verified to match this device Termux. No SMS/contact/location APIs are included. This subset is for this old phone only, not the frozen main release.

Modified for this project: TextToSpeechAPI implements completion acknowledgement, explicit engine validation and longer initialization; receiver/manifest restrict the exposed API subset. GPL-3.0 applies to this subtree, including modifications. Full text: COPYING. No upstream claim of endorsement.
