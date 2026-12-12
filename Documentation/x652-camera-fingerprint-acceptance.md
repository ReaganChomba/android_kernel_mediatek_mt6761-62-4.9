# X652 camera and fingerprint acceptance, 2026-12-12

The black primary-camera preview and missing fingerprint Settings entry are
resolved on the image built from 5d080820699c0301bfd0a38eae868b860b2b1353.
This records bounded hardware tests, not certification of the whole kernel.

## Source changes and reason

Commit 14e3dd273 publishes `[FINGERPRINT=sunwave_tee]` in `/proc/rlkdevinfo`
after Sunwave identification. Stock's `rlkdevinfo_proc_show` at linked address
0xffffff80082af3c8 emits the fingerprint field at 0xffffff80082af4f4; saved
stock device output confirms the exact line. The proprietary Android HAL uses
it for vendor selection. Successful SPI probing alone was insufficient.

Commit 5d0808206 restores the S5K3P9SX GET_PDAF_INFO table, matching the native
380-byte SET_PD_BLOCK_INFO_T layout and stock scenarios 0..2. Other observed
main-sensor HDR/VC/PDAF-mode/temperature calls retain stock no-op behavior.
The root-writable PDAF diagnostic switch remains at its default enabled value.
No donor sensor tables, unverified fingerprint driver or secure-world image
was substituted. The separate contribution was preserved and revalidated.

## Build and device identity

- GitHub Actions run 48997903388 completed successfully. Artifact source.json
  names the source commit above, distinct from the workflow's own commit.
- Build log compiles native_feature.o and x652_sunwave.o. No warning line
  naming either source was found; this is not a claim of a warning-free tree.
- Kernel banner: Linux4.9.117, Dec12 16:28:54 UTC2026.
- Deployed boot SHA256:
  b145531cc30e89af5263ebacaec97ddda53e1d71393001a48ef3e423f16cbfd0.
- Resolved config retains FT8006P_NO_FLASH_COMMON=y, SUNWAVE_TEE_FINGERPRINT=y,
  MICROTRUST_FP_DRIVER=y, TEE version280 and all six camera selections.

## Observed operation

Front and rear preview passed the diagnostic app according to the supplied
handoff. Subsequent tests used the stock camera app, verified active ID0/ID1
before shutter, and produced new MediaStore records on both cameras:

| Camera | Saved output dimensions | File size |
|---|---|---|
| Rear, ID0 | 4896 x 6528 | 8,593,067 bytes |
| Front, ID1 | 6528 x 4896 | 8,032,853 bytes |

These are processed-image dimensions, not native sensor resolution claims.
Photos stayed on the phone. CameraService showed continued frame delivery
and one frame on each still-related output; camera clients were released at
test completion. The bounded test log contained no ISP_WaitIrq timeouts,
TG_ERR, I2C-write-failure or panic/Oops markers. Historical teardown warnings
remain distinguishable from new capture failures.

Fingerprint is visible under Security & location. The HAL logged successful
sensor opening. The user confirmed enrollment and fingerprint unlocking;
FingerprintService then showed one enrolled print, three successful accepts
and no lockout. Existing Sunwave/TEE device labels and vendor services remain
intact. No biometric templates, keys, provisioning data or TA payloads were
extracted.

## Regression evidence

The workspace camera_closure_20261212 contains original-instruction replay
and 43 passing comparisons of the actual integrated metadata table/dispatch
excerpt, including untouched output tails and full-width invalid scenarios.
The existing scenario-query test passes420 comparisons with default PDAF
enabled. The complete existing RAW lifecycle/exposure/ID/get-info/CCU replay
suite passes unchanged. Host replay is independent of hardware acceptance.

## Limits

Still saving and preview work; photo quality, autofocus behavior, video,
HDR/portrait/macro/wide/auxiliary modes and long endurance are not certified.
Ancillary sensor features remain explicit unsupported paths, including
front requests for3126. Calibration writer, complete OTP validation and full
ISP/SENINF/CCU/lens equivalence remain open. Fingerprint wake/suspend/re-enroll
testing and non-fingerprint Microtrust object equivalence remain open.

Raw local logs contain identifiers and are intentionally not included here.
No further functional kernel edit or flash was required for this acceptance
pass; a documentation update alone does not require another kernel build.
