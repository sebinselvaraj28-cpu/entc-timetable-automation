# Academic data migration

Source: a database built by the V1 seed code (`backend/app/seed`). Later edits in a live V1 database, and the Excel and PDF reference files, were not checked.

Imported: 17 faculty, 22 subjects, 5 classes, 16 batch groups, 12 rooms, 67 of 68 teaching requirements.

## Needs approval
- No action: requirement 49 (4 h theory, RUY) has no class; V1 had already excluded it as an external Computer Department allocation.
- V1 requirement 7 is co-taught (VMJ / PG); V2 clash-checks only the first teacher.
- Every V1 seed subject is marked COORDINATED, but the brief says Marathi and ESDL A1/A3 are independent.
- The V1 audit lists 25 subjects and 19 batch groups; the seed code yields 22 and 16.

## Generation check
One 60-second-limit run: feasible, 144 sessions scheduled, 25 unscheduled entries (many are practicals). Cause not yet investigated.

## Run
From `backend/`: `python -m scripts.import_legacy_academic_data V1.db V2.db` previews; add `--apply` to save. V2.db must be empty.
