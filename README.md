# Portable Frame Aligner

Rebuild the timing and framing of one reference shot from an alternate version. An editor supplies two clips. Perplexity Portable Computer Local chooses checks, directs the conform and records a review. A human decides whether to use it.

## Run locally

Use Linux with Python 3.12+, NumPy, OpenCV with SIFT, FFmpeg and ffprobe (prores_ks, libx264 and libvpx), a browser and Zenity for the optional file picker. For a clean Linux environment with pip, use the following commands from the extracted folder.

```sh
/usr/bin/python3 -m venv --copies .venv-local
.venv-local/bin/python -I -m pip install --only-binary=:all: -r requirements.txt
chmod +x launch.sh go
./launch.sh --demo
```

Use system Python on Linux with venv support. This creates a dedicated environment within the project. Installation requires the packages or a local wheel cache. The launchers restrict executable lookup to /usr/bin and /bin. Subsequent runs are offline.

For this unequal-length demo leave Lock frame indices unchecked. Drag the green task into Perplexity Local and send. Allow only the expected project operations. Local file access may trigger a prompt. Keep the server running while you review. The page polls the current case. Launch with two absolute file paths to use other clips, or select Choose clips, first the reference and then the take. A new selection creates a new case. Finish an active run before switching. Reopen an existing case with ./launch.sh followed by its ID.

## Agent tools

```
id=$(./go register /path/plate.mov /path/take.mov)
./go "$id"
./go "$id" analyze
./go "$id" render-check
```

The first call returns up to 24 contiguous exception ranges, plus counts, hashes and the weakest fits. EDGE counts are summarized separately. Use frames FIRST LAST only for detail. The agent can choose render-check or qc-check, both of which verify source and output hashes before review. Separate render, qc and verify remain available. A normal drag task takes three CLI calls including the review. Local permission prompts depend on Perplexity. Stop if it requests a different interpreter. Do not grant general access to a Python installation. After verification, use review with the actual report as a single quoted argument. The review locks the case. A preview check covers hashes only. Zero measured master frames is expected for previews. Cite timecode, frame numbers, uncertainties and manual follow-ups. Failed checks do not certify anything. inputs.json, events.jsonl, state.json and alignment.json stay in runs/CASE. The trace records CLI actions, without authenticating who ran them. Keep runs private.

## Inspect the conform

Drag across the wipe. Select Difference ×2 to highlight residuals including color changes. Step to each orange hold. Inspect at native resolution before delivery. Browser playback is a compressed proxy. Use map.csv and the native master for exact frame references.

Each version folder contains a three-panel overlay.mp4, preview.webm, blend.mp4, map.csv and match.md. Full render adds a silent matched.mov, 10-bit ProRes 422 HQ with the reference raster, frame count, frame rate and non-drop timecode where present. No audio, automatic color match, LUT, manual subject mask, synthesized in-between frames or generative edge fill. Unknown color metadata may be tagged BT.709. Check color and levels separately.

The engine uses short-shot motion, feature matches, monotone temporal alignment and smoothed affine transforms. DIRECT maps a real take frame. HOLD reuses one. BLACK marks a detected black plate frame. SKIP indicates unused take frames. EDGE estimates exposed borders in output pixels. DRIFT warns about the upper tail of local fit error. WEAK indicates weak temporal similarity. RESIDUAL flags a measured post-render median distance over 2.5 px at 1080-equivalent height. UNVERIFIED means no reliable measurement. Mean and P95 summarize frame medians on accepted feature matches. A low median can hide local drift or a moving subject.

Use a single progressive, square-pixel SDR shot with stable texture, 5–600 frames per input, constant cadence and even dimensions. No drop-frame timecode. Avoid unrelated shots, scene cuts and extreme appearance changes. VFR detection is heuristic. Check letterboxing, occlusion, different frame rates and border crops by hand.

## Reproduce

Run OPENBLAS_NUM_THREADS=1 .venv-local/bin/python -EsB -m unittest -v for the generated camera and timing fixture. It leaves an isolated case and files in runs. No external service is needed for that engineering test.

## Performance transfer and fixed crop

Choose Align pair, then Lock frame indices 1:1 before sending the task to Perplexity if the two clips already share the same timing. The command analyze lock refuses unequal counts or rates. It aligns the image while keeping source index i for plate index i. Leave it off to correct missing and duplicate frames. A hold maintains duration but cannot recover the missing gesture. No mode reconstructs acting or guarantees a performance match.

After verification, scroll to Motion / Border Check. Drag the crop task to Perplexity Local. A single center zoom covers the estimated borders with a four-pixel guard. The limit is 1.25×. Check letterboxing, faces and borders by eye. For compositing apply the same crop to both layers or keep the original matched.mov.

The paired movement screen compares forward/backward-checked optical flow at common screen points on a 480-wide proxy. The 95th percentile above 3 px at 1080-equivalent height flags a transition. Under 12 points is unmeasured. Luma cuts are skipped. These measurements cannot prove subject identity or isolate acting from camera movement.

The separate crop pass keeps the original review intact.

```
./go CASE crop
./go CASE crop inspect
./go CASE crop render
./go CASE crop review "$report"
```

Run OPENBLAS_NUM_THREADS=1 .venv-local/bin/python -B -m unittest for alignment and crop tests.
