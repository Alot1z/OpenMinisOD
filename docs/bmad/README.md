# BMad planning docs — OpenMinisOD

This folder holds the BMad Method v7 planning artifacts for the two changes
requested for an iPhone 15 Pro on iOS 27.0.1 with no Mac:

1. **On-device models** — a keyless "On-device" provider with Apple Foundation
   Models and an in-app llama.cpp engine for GGUF models from Hugging Face.
2. **Unsigned IPA by GitHub Actions** — a macOS workflow that builds the native
   dependencies, builds the `Minis` scheme unsigned, and uploads
   `OpenMinisOD-unsigned.ipa`.

## BMad v7 install

Installed with the official installer:

```
npx bmad-method@7.3.0 install -d . -m method -t cursor -y --no-telemetry --copy
```

BMad v7 stores its skills in `.agents/skills/` and its lock file in
`skills-lock.json` (25 skills, source `bmad-code-org/BMAD-METHOD`, commit
`2047f07bc848a1f92fa28790237092cf3d260427`). The `_bmad/` folder holds the
project manifest (`manifest.yaml`) and the agent/workflow indexes
(`agents.md`, `workflows.md`) that point at those installed skill files.

## Documents

| File | Purpose |
|---|---|
| [product-brief.md](product-brief.md) | Product brief: who, what, why, constraints |
| [prd.md](prd.md) | PRD: goals, functional and non-functional requirements, out of scope |
| [architecture.md](architecture.md) | Architecture: provider integration, engines, download manager, CI workflow |
| [epics-and-stories.md](epics-and-stories.md) | Epics, stories and acceptance criteria |
| [dev-log.md](dev-log.md) | Development log: what was built, decisions, deviations, evidence |
| [code-review.md](code-review.md) | Code review pass and open risks |

## Status summary

- Code for both goals is written and committed on the working branch.
- The build could **not** be run in the cloud workspace (Linux, no Xcode, no
  Swift toolchain, no macOS runner). The GitHub Actions workflow is the first
  real compile; it was not triggered from this workspace.
- BMad v7 is installed for real with the official installer.
