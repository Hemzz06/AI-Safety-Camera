# Milestone 6C — Release Readiness

Prepared: **2026-11-26**  
**Decision: NOT READY FOR RELEASE.** Critical real-browser and physical-device acceptance items remain incomplete. No workflow is marked passed without execution evidence.

## Gate summary

| Gate | Status | Evidence / limitation |
|---|---|---|
| Backend automated tests | PASS | Carry-forward result: 84 passed, 1 skipped. Test output is recorded in the prior Milestone 6B conversation; command: `python -B -m pytest -q -p no:cacheprovider`. Date: 2026-11-26. |
| Frontend automated tests | PASS | Carry-forward result: 48 passed. Test output is recorded in the prior Milestone 6B conversation; command: `npm test -- --reporter=dot`. Date: 2026-11-26. Some camera/API tests use mocks. |
| Frontend production build | PASS | Carry-forward `npm run build` output recorded in the prior Milestone 6B conversation; `frontend/dist/`. Date: 2026-11-26. |
| CORS configuration and API checks | PASS — API-level | Explicit origin parser and tests cover both hostname variants, preflight, normal requests and unlisted-port rejection. No actual browser-origin network request was verified in this acceptance. Evidence: `backend/app/config.py`, `backend/tests/test_config.py`, `backend/tests/test_api.py`. Date: 2026-11-26. |
| Live-camera route documentation | PASS — documentation review | README and integration docs now describe separate live-camera routes/socket versus uploaded-video sessions. Evidence: files listed in `DEFECT_REGISTER.md`. Date: 2026-11-26. |
| Demo Mode real-browser workflow | BLOCKED | A prior browser observation showed only the empty state and SIMULATION label. No real MP4 upload, processing, playback/seek, timestamp overlay check or successful workflow screenshot was completed. |
| Live Monitoring on physical camera | BLOCKED | No permission prompt or physical camera session was tested. Mocked frontend tests are not device evidence. |
| Genuine incident review and persistence | BLOCKED | No genuine incident was opened and reviewed in the browser; no post-refresh state was verified. |
| Settings, mobile/responsive, keyboard/focus, console/network | BLOCKED | These browser checks were not completed. |
| Successful workflow screenshots/recording | NOT TESTED | No saved artifact exists for a successful real-browser or physical-device workflow. The empty Demo Mode screenshot was displayed during prior inspection but was not saved as a repository artifact. |
| Starlette/httpx warning | PASS — reviewed; maintenance open | Warning remains. No dependency upgrade was made; see `DEFECT_REGISTER.md` MAINT-01. |

## Release blockers

Complete and attach evidence for all `BLOCKED` checklist rows in [`MILESTONE_6C_CHECKLIST.md`](MILESTONE_6C_CHECKLIST.md):

1. Real Demo Mode upload and completed processing with playback, seek and detection metadata/overlay comparison.
2. Physical webcam permission, real backend person detection, stop/cleanup and reconnect.
3. Genuine incident history/detail review and persistence after refresh.
4. Settings, desktop/mobile layout, keyboard/focus, browser console and failed-request review.
5. Saved screenshots or recordings from successful workflows, with test date, browser/device and evidence paths.

Do not change API contracts, model weights, or thresholds to satisfy acceptance. Do not create fake incidents or detections. Keep the release decision **NOT READY** until all critical items have actual execution evidence and defects are triaged.

## Evidence handling

For each completed row, store artifacts in a dated folder such as `docs/acceptance/evidence/2026-11-26/` or another agreed project evidence location, then record the exact path in the checklist. Include sanitized API/Network captures and session/incident IDs. Avoid capturing unrelated personal browser content. Physical-camera evidence must identify the device/browser and state explicitly that the camera was real.
