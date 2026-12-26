# Product brief — On-device models + unsigned IPA

## Problem

OpenMinis (this fork, `Alot1z/OpenMinisOD`) is an iOS agent app whose models
all come from cloud providers that need an API key or account sign-in. The
primary user has an iPhone 15 Pro on iOS 27.0.1 and no Mac. They sideload an
unsigned IPA themselves and want two things:

1. Models that run on the phone with **no API key and no cloud call**.
2. A repeatable way to get an **unsigned IPA** without owning a Mac.

## Who

- Primary user: sideloads an unsigned IPA on an iPhone 15 Pro
  (A17 Pro, 8 GB RAM, iOS 27.0.1).
- Secondary: anyone building this fork on GitHub Actions.

## What we build

### Goal 1 — On-device models

A new provider type **On-device** in the existing provider system:

- **Apple Foundation Models** (iOS 26+, iPhone 15 Pro is supported). Text
  generation only, behind the existing `LLMProvider` protocol. No download, no
  key.
- **In-app GGUF engine**: llama.cpp (via the `LlamaSwift` Swift package). The
  user downloads models inside the app from Hugging Face. Model families:
  Gemma, Qwen 3, LFM 2.5, LFM 3, MiniCPM, SmolLM, Granite, Ministral, Dolphin
  Llama, and PrismML Ternary Bonsai 2.
- A model list with sizes and a download manager (progress, cancel, delete).
- Same provider interface as cloud providers, so chat, tool calls and the agent
  loop work. Tools use a plain JSON text protocol rather than per-family native
  tool parsers.

### Goal 2 — Unsigned IPA through GitHub Actions

A real workflow in `.github/workflows/main.yml` on `macos-15` (or newer) that
runs on `workflow_dispatch` and on push to `main`:

1. Installs Homebrew packages (`ninja llvm libarchive pkg-config go`), Meson
   and the Metal Toolchain.
2. Copies the build-time customization templates.
3. Runs `deps/build_lame.sh`, `build_ffmpeg.sh`, `build_ish.sh`,
   `prepare_alpine_rootfs.sh`, `build_rclone_ios.sh` in that order.
4. Builds the `Minis` scheme for generic iOS device with
   `CODE_SIGNING_ALLOWED=NO` and a `derivedDataPath`.
5. Copies `Minis.app` into `Payload/`, zips `OpenMinisOD-unsigned.ipa` and
   uploads it as an artifact.
6. Caches native dependency outputs; job timeout 350 minutes (under 6 hours).

## Honest constraints

- Small models (1B to 4B) run on the phone but may be **weak at multi-step
  agent work**. They are good for chat, summaries and simple tasks. The UI and
  docs say this plainly.
- No other app's models can be used on iOS, so all local inference lives in
  this app.
- PrismML Ternary Bonsai 2: the dense `PTQ1_0` / `PQ2_0` packs need the PrismML
  llama.cpp fork. Upstream llama.cpp (pinned here at b13368, from
  `LlamaSwift` 3.2.0) runs the `Q2_0` pack from b11556 onward, so the catalog
  offers `Ternary-Bonsai-2-2B-Q2_0.gguf`.
- The fork is GPLv3 (inherited). No new public repo, no upstream changes, no
  personal data in commits, author `Alot1z`, no AI footer.

## Success signals

- The "On-device" provider can be added with no key.
- A GGUF model can be downloaded in the app, then selected in chat and used by
  the agent loop.
- Apple Foundation Models appears when available (iOS 26+), with a clear reason
  when not.
- A push to `main` or a manual run produces `OpenMinisOD-unsigned.ipa` as a
  workflow artifact.
