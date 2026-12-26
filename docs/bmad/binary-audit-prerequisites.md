# Binary Audit Prerequisites: Gate Before IPA-BINARY-AUDIT-001

This is the pre-audit gate for a binary-level audit of the unsigned iOS IPA.
IPA-BINARY-AUDIT-001 must not start until every gate item below comes from one
real build run and is proven by that run's own files.

## Gate items

| # | Gate item | What counts as proof | Current state |
| --- | --- | --- | --- |
| 1 | Resolved dependency graph captured during the build | A real `Package.resolved` (or equivalent SwiftPM resolver output) produced by `xcodebuild` in the build run, listing every resolved Swift package with its exact version and revision/checksum | **Not present.** No `Package.resolved` is tracked; input pins were changed to `exactVersion` at commit `e935c523`, but they are provisional until a real Mac build proves them |
| 2 | Binding to the exact IPA SHA-256 | The resolved dependency graph is recorded with the SHA-256 of the exact IPA file it built, and that value equals the `OpenMinisOD-unsigned.ipa.sha256` sidecar checked by `scripts/validate_unsigned_ipa.py` | **Not present.** No IPA exists yet |
| 3 | Same run and artifact provenance | The dependency graph, the IPA, the SHA-256 sidecar and `BUILD-PROVENANCE.md` must all come from the same workflow run id, run attempt and uploaded artifact. A provenance file from another run, or a hand-edited one, fails this item | **Not present.** `Write build provenance` in `.github/workflows/main.yml` records run id/attempt and source commit, but no run has completed |
| 4 | Audited source commit | The provenance source commit must equal the commit the audit covers, and the branch tip must match it; the resolved pins must be committed if the audit is to cover them | **Not present.** No completed run |

## Declared-pins fallback rule

The provenance step lists declared `XCRemoteSwiftPackageReference` pins from
`src/ios/Minis.xcodeproj/project.pbxproj` when Xcode did not produce a
`Package.resolved`. That fallback is acceptable for development only.

**The declared-pins fallback never counts as a PASS for
IPA-BINARY-AUDIT-001.** A provenance file that only lists declared pins fails
gate item 1, and therefore fails the gate as a whole.

## Other holding rules

- The exact Swift package pins stay provisional until a real Mac build proves
  them. Do not change them before that proof.
- No workflow dispatch or retry on hosted macOS runners until the runner
  capacity conditions change.
- No Release is created for these runs.

## What is needed to clear the gate

1. One successful workflow run on a real Mac runner for the audited commit.
2. From that run's artifact: the IPA, `OpenMinisOD-unsigned.ipa.sha256`, the
   validation report, `BUILD-PROVENANCE.md` and the captured resolved
   dependency graph.
3. A check that the dependency graph's IPA SHA-256 equals the sidecar and the
   actual IPA hash, and that all four files name the same run id, run attempt,
   commit and artifact.
4. Only then start IPA-BINARY-AUDIT-001; if the resolved graph shows pins that
   differ from the provisional exact pins, record them and decide before the
   audit.

## Not verified without a Mac

- Swift compile and real resolution of the five package pins.
- Generation and contents of `Package.resolved`.
- The output of `Write build provenance` on a macOS runner.
- Any binary inspection of `Minis.app` or the IPA.
