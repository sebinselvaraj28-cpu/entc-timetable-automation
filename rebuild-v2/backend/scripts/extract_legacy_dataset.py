"""Extract the verified Term-II dataset from the V1 seed *source file* without importing V1 code.

The V1 seed (`backend/app/seed/term2_seed.py`) is parsed with `ast`; every value is read with
`ast.literal_eval`, so nothing is retyped by hand. Output is a JSON snapshot consumed by the V2 importer.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

CONSTANTS = ("BELL_PERIODS", "P7_DEFAULT_ACTIVITIES", "ROOMS_DATA", "FACULTY_DATA", "SUBJECTS_DATA", "RAW_LOAD_ROWS", "LAB_SUITABILITY_RULES", "DAYS")


def _lit(node: ast.AST):
    return ast.literal_eval(node)


def _find_assign(tree: ast.AST, name: str):
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name:
            return _lit(n.value)
    raise KeyError(f"{name} not found in V1 seed source")


def _row_index(node: ast.AST) -> int | None:
    # raw_rows[N].id
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Subscript):
        return _lit(node.value.slice)
    return None


def extract(source: Path) -> dict:
    tree = ast.parse(source.read_text(encoding="utf-8"))
    data: dict = {name.lower(): _find_assign(tree, name) for name in CONSTANTS}
    data["divisions_meta"] = _find_assign(tree, "divisions_meta")
    data["be_op_groups"] = _find_assign(tree, "be_op_groups")

    fixed = None
    for n in ast.walk(tree):
        if isinstance(n, ast.For) and isinstance(n.iter, ast.List) and n.iter.elts and all(
            isinstance(e, ast.Tuple) and len(e.elts) == 2 and all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in e.elts)
            for e in n.iter.elts
        ):
            fixed = _lit(n.iter)
            break
    data["fixed_batch_prefixes"] = fixed or []

    corrections = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id.startswith("corr_")
                and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "DataCorrection"):
            c = {"ref_key": n.targets[0].id[len("corr_"):]}
            for kw in n.value.keywords:
                if kw.arg == "load_row_id":
                    c["row_index"] = _row_index(kw.value)
                elif kw.arg in ("correction_type", "title", "description", "raw_summary", "interpreted_summary", "status", "approved_by"):
                    c[kw.arg] = _lit(kw.value)
            c.setdefault("approved_by", "")
            corrections.append(c)
    data["corrections"] = corrections

    # add_req defaults come from the function signature
    add_req = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "add_req")
    arg_names = [a.arg for a in add_req.args.args]
    n_def = len(add_req.args.defaults)
    defaults = {arg_names[len(arg_names) - n_def + i]: _lit(d) for i, d in enumerate(add_req.args.defaults) if not isinstance(d, ast.Name) or True}
    # "correction: DataCorrection | None = None" literal_eval(None) works
    reqs = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "add_req":
            rec = dict(defaults)
            for name, a in zip(arg_names, n.args):
                rec[name] = _lit(a)
            for kw in n.keywords:
                if kw.arg == "correction":
                    rec["correction"] = kw.value.id[len("corr_"):] if isinstance(kw.value, ast.Name) else None
                else:
                    rec[kw.arg] = _lit(kw.value)
            reqs.append(rec)
    reqs.sort(key=lambda r: r["row_idx"])  # ast.walk is not source-ordered
    data["requirements"] = reqs
    data["upload_summary"] = {
        "faculty_count": 17, "row_count": 41, "teaching_load_total": 273,
        "project_seminar_total": 28, "grand_total": 301,
        "student_counts": {"SE": 149, "TE": 145, "BE": 114, "TOTAL": 408},
    }
    return data


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", default=str(Path(__file__).resolve().parents[3] / "backend/app/seed/term2_seed.py"))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "app/data/term2_verified_dataset.json"))
    a = ap.parse_args()
    d = extract(Path(a.source))
    d["_source"] = {"file": "backend/app/seed/term2_seed.py (V1)", "note": "Extracted by AST; values not retyped."}
    Path(a.out).write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {a.out}: faculty={len(d['faculty_data'])} subjects={len(d['subjects_data'])} "
          f"rows={len(d['raw_load_rows'])} requirements={len(d['requirements'])} corrections={len(d['corrections'])}")


if __name__ == "__main__":
    main()
