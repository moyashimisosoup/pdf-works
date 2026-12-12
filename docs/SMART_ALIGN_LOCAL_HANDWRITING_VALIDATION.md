# Independent local handwriting validation and distribution checklist

Do not use actual exams, student data, names, or school forms. Collect independently written numeral-only examples from consenting adults. Store outside the checkout; no upload, screenshots, artifacts or Git commits of handwriting. Use local Python environment already installed for PDF Works evaluation, then run:

```powershell
$env:PYTHONPATH = (Join-Path $PWD 'src')
python scripts/evaluate_local_numeral_crops.py C:\local-eval\manifest.csv C:\local-models\ppocrv5.onnx C:\local-models\mnist-12.onnx --maximum 40 --consented-numerals-only
```

CSV exact header image,expected,script. Relative PNG/JPEG crop paths in the manifest folder; truth e.g. 23, category arabic/kanji/mixed_id/negative. For negatives truth blank. Use isolated files without names or identifying metadata. Tool prints group aggregates only, no image or filenames, no network calls. Do not run this on CI or with student answers. The tool does not verify whether the writing is genuine or consented. Keep tuning writers separate from holdout writers; target at least 5 holdout writers, 1–40 both scripts per writer, plus negative/mixed controls, vary pen/scanner and number shape. Include real local scanned PDF registration/export tests separately; cropped evaluation is not end-to-end. Holdout targets proposed: >=85% correct candidates separately on Arabic and kanji, zero wrong proposals in negative controls and report all wrong separately; no automated approval. If insufficient or errors, investigate and do not publish. No forced substitutions or inference based on missing numbers.

## Distribution gates
- Existing App Factory Windows Kit catalog checked; reuse existing PDF Works integrated build, runtime prerequisites, updater/rollback, notices and license gate. No migration.
- RapidOCR fixed v3.10.0 model hash 5825fc7ebf84ae7a412be049820b4d86d77620f204a041697b0494669b1742c5. Later pinned registry and license at 0eef63ec6f4c73b61d94779a18aa9c164971bc4c cover the exact artifact. PaddleOCR upstream pinned 5cf92330404ea5860077b488557bdce2268e980e LICENSE Apache-2.0; dictionary blob 567898b49de2707853454682f05e0c504c0085b9. Check embedded alphabet exact equality with pinned dictionary; equality is provenance evidence not independent legal clearance. Check applicable NOTICE, attribution and dictionary-specific terms, then copy full notices with verified model receipt. Retain no-runtime-network and hash check.
- Do not enable frozen UI or bundle candidate until above conditions and independent quality review are met. Then verify missing/corrupted model failure, normal Arabic mode, both added modes in actual EXE, no external requests, existing PDF review/export and updater/rollback/VC requirements, fresh installation. User-approved direct publication only after these gates.
