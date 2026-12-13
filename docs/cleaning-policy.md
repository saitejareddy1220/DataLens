# Cleaning policy

All operations are optional, explicit, ordered and applied to a copy. Preview precedes Apply. The cleaning module returns new frames, per-operation counts, baseline/candidate profiles and scores, and deterministic Apply/Undo/Reset transition results. The Streamlit interface enforces confirmation, acknowledgement, and session-state rules.

## Operations

1. **Trim selected columns:** Python Unicode whitespace stripping on nonmissing cells. If result is empty, store missing. Missing values remain missing. Headers are never cleaned.
2. **Replace selected tokens:** require explicit selected columns and nonempty literal token list. Exact, case-sensitive match against values at that point in the operation order. No trimming, regex or case folding. Replace with missing. Do not export token strings.
3. **Drop exact duplicates:** compare every current column; keep first in current row order. Never sort implicitly.

Run the configured batch in displayed order. Before editing, show baseline dataset metrics and score for the current working frame. Preview reports changed cells per cell operation, removed rows per drop operation, candidate final shape and candidate metrics/score, computed from the candidate copy using the exact definitions in quality-score.md. If one cell changes in multiple operations, count it for each operation. Apply only if source revision and operation list still match; reject stale previews. Empty/no-change batches create no history entry. Each individual operation is idempotent. Same ordered batch and same input yield identical output; a second explicit batch Apply may change data due to operation order. Reruns never replay a batch.

## Apply, Undo and Reset

Apply atomically swaps in a new working frame and retains exactly one prior frame/history snapshot. After Apply, show metrics/score for the applied working frame; these equal the preview candidate metrics. Undo restores the exact pre-Apply frame and its metrics/score once, then clears the undo slot; no redo. Reset requires confirmation and restores canonical source, clears history/undo, invalidates previews, and shows original-source metrics/score. New upload is fully validated before replacement. Failed or canceled replacement preserves current frame, history and acknowledgement. Replacing changed data requires confirmation even for identical bytes.

For datasets whose headers collide after export sanitization, users can inspect/profile and preview cleaning, but cannot Apply until the separate recovery warning acknowledgement is checked. The gate must be enforced by the Apply action itself. Acknowledgement lifecycle and text are specified in security.md.

## Acceptance cases

- Rows `" NA "`, `" "`, `"001"`; trim then replace token `NA`: trim changes two cells, replacement changes one, final values missing, missing, `001`. Drop duplicates removes one duplicate when present. Undo restores pre-Apply frame/history exactly.
- Token replacement `NA` then trim on `" NA "` demonstrates order sensitivity: first batch leaves `NA`; a second explicitly requested preview/Apply changes it to missing. Rerunning the UI alone must not reapply either batch.
- Verify stale preview rejection; Apply failure leaves state atomic; source bytes/frame never change; individual operations are idempotent; repeated batch on identical input returns identical results.
- Verify collision-blocked Apply cannot mutate frame/history/undo without acknowledgement, including direct handler invocation; warning remains visible after acknowledgement. See security.md for upload-bound acknowledgement lifecycle and no-recovery disclosure.
- For a fixture with nonzero missingness and a duplicate row, assert baseline metrics equal the current frame; candidate metrics equal independently calculated results from preview without mutation; after Apply displayed metrics equal the candidate; Undo restores the exact prior metrics; Reset restores exact original-source metrics. Assert score and all metric fields use quality-score.md definitions.
