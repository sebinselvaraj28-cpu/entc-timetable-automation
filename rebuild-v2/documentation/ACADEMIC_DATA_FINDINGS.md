# Academic Data Findings (Phase 2)

Companion to `ACADEMIC_DATA_MIGRATION_REPORT.md` (auto-generated). This file records what was *verified by running code*, and what still needs a human decision.

## 1. The previous V2 seed was placeholder data, not a reduced copy of the real data

Evidence: `seed_service.py` before this change.

| Item | Old V2 seed | Verified V1 seed (now imported) |
|---|---|---|
| Faculty names | Invented, e.g. "Prof. T. G. Thakare", "Prof. J. D. Patil", "Prof. M. Sharma" | "Mrs. T. G. Thite", "Mrs. J. D. Palkar", "Mr. Mahesh Sapte" … |
| Faculty count | 12 + NONE | 17 + NONE |
| Subjects | 12 invented (PCC-201-ETC "Signals & Systems", DLD, DSP …) | 22 real (PCC-252-ETC Signals and System, MDM-271-ETC OOPS …) |
| Practical batches | A1–A3, B1–B3, T1–T6, BE1–BE3 | SA1–3, SB1–3, TA1–3, TB1–3 + 4 provisional BE groups |
| Academic loads | 22 sample rows | 67 loads derived from 41 verified load-sheet rows |
| Bell schedule | P1 starts 09:00 | P1 starts 08:45 (matches `reference timetable_format.jpeg`) |

The V2 performance benchmark ("13 faculty, 22 loads") was therefore run on sample data.

## 2. Counts that do not match the V1 audit

- V1 seed produces **22 subjects and 16 practical groups** (12 fixed + 4 provisional BE). The audit says 25 and 19. The seed alone cannot explain the extra 3 + 3; they likely come from edits in the live V1 database. **A current V1 database export is needed to settle this.** Nothing was invented to reach the audit figures.
- The 741 scheduled sessions in the audit is a V1 result (per-batch rows), not source data.

## 3. Load-sheet reconciliation (reported vs derived hours)

Seven faculty differ between the hours printed on the load sheet and the hours derived from the normalised requirements. All are explained by documented interpretations:

| Faculty | Reported | Derived | Cause |
|---|---:|---:|---|
| DDK | 10 | 9 | Project Phase-II raw 2 h interpreted as provisional 1 h |
| DAJ | 16 | 12 | BE Mobile Computing practical: load sheet assumes 3 batches (6 h); V1 models 1 provisional group (2 h) |
| JDP | 18 | 14 | Same, BE Fiber Optics |
| CHJ | 16 | 12 | Same, BE Digital Marketing & DBM |
| DG | 16 | 12 | Same, BE I&E |
| RUY | 17 | 13 | External Computer-dept IoT (4 h) excluded from E&TC generation |
| PG | 17 | 16 | SE-A Marathi theory attributed once as "VMJ / PG" |

**Consequence:** BE practical/tutorial hours are under-represented (1 provisional group instead of the 3 batches the load sheet implies). Needs your decision on the real BE batch structure.

## 4. Items that need approval (kept visible, not silently resolved)

- SE-A Marathi theory: attributed "VMJ / PG" provisionally (both faculty blocked).
- BE Project Phase-II: provisional 1 h slot vs raw 2 h / syllabus 10 h.
- 4 BE operational practical groups are provisional.
- Faculty titles differ between sources. The reference timetable image shows "Dr. T. G. Thite", "Dr. D. D. Kulkarni", "Dr. V. M. Joshi", "Mrs. Chetana Jain" and "Mr. Pawan Waghmare"; the V1 seed has "Mrs. T. G. Thite", "Ms. D. D. Kulkarni", "Dr. V. M. Joshi", "Mrs. C. H. Jain". The V1 seed values were imported unchanged; please confirm the correct titles/names.
- Reference signature block names (Mrs. A. O. Vaidya, Time table in charge; Dr. D. D. Kulkarni, HOD; Dr. V. M. Joshi, Dean Academics) will be used for the export phase only after you confirm them.

## 5. Generation on the real data (measured, not assumed)

Run: real dataset, 20 s solver limit (the API maximum), SQLite, local machine.

- 144 sessions scheduled, 25 unscheduled (49 hours), **0 hard conflicts**, status FEASIBLE (not proven optimal).
- All 25 unscheduled are practicals/tutorials: 6 each in SE-A, SE-B, TE-A, TE-B (plus 1 SE-A tutorial). BE is fully scheduled.
- V1 counts "practical *blocks* per day ≤ 2"; V2's solver counts practical *periods* per day ≤ 2, which allows only one 2-hour practical per class per day. This is a semantic difference worth fixing.
- It is **not confirmed as the cause**: raising the V2 limit to 4 periods made the result worse (39 unscheduled, 5 hard conflicts), because the validator enforces the same cap. This needs proper investigation in the scheduling phase.
- Previous benchmarks on 13-faculty sample data do not represent this workload.

## 6. What changed (code)

- Schema migration `3b7c1a9e52d4` (verified: upgrade, downgrade, no model drift).
- New tables: `load_sheet_uploads`, `load_sheet_rows`, `data_corrections`; new columns on faculty, subjects, divisions, batch groups, academic loads.
- `scripts/extract_legacy_dataset.py` (AST extraction from the V1 seed) and `scripts/import_legacy_academic_data.py` (dry-run, idempotent, SQLite-only unless `--allow-remote`, refuses `ENVIRONMENT=production`).
- `seed_service.py` imports the verified dataset into an *empty* database only.
- 11 new tests (`tests/test_academic_import.py`); full backend suite: 21 passed.
