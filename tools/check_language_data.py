"""Check (and optionally clean) the Zomi language data files.

    python -m tools.check_language_data          # report problems
    python -m tools.check_language_data --fix    # also clean: trim spaces, drop exact duplicates, sort

Files checked (in data/):
    glossary.csv           zomi,english,note
    dictionary.csv         zomi,english,part_of_speech,category,example
    translation_pairs.csv  zomi,english
"""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

FILES = {
    "glossary.csv": ["zomi", "english", "note"],
    "dictionary.csv": ["zomi", "english", "part_of_speech", "category", "example"],
    "translation_pairs.csv": ["zomi", "english"],
}
REQUIRED = ["zomi", "english"]          # must never be empty
CATEGORIES = {"health", "conflict", "government", "place", "time", "number", "slang", "general"}


def load(path: Path, columns: list[str]):
    """Return (rows, problems). Rows are dicts; problems are human-readable strings."""
    problems = []
    if not path.exists():
        return [], [f"file is missing - create it with the header: {','.join(columns)}"]
    with open(path, encoding="utf-8-sig", newline="") as f:   # utf-8-sig also handles Excel's BOM
        reader = csv.DictReader(f)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in columns if c not in header]
        if missing:
            return [], [f"header is missing columns: {missing} (header found: {header})"]
        rows = []
        for line_no, raw in enumerate(reader, start=2):        # line 1 is the header
            row = {k.strip(): (v or "") for k, v in raw.items() if k}
            if None in raw:
                problems.append(f"line {line_no}: too many columns (a comma inside a value? put that value in quotes)")
            for c in REQUIRED:
                if not row.get(c, "").strip():
                    problems.append(f"line {line_no}: '{c}' is empty")
            for c in columns:
                v = row.get(c, "")
                if v != v.strip() or "  " in v:
                    problems.append(f"line {line_no}: extra spaces in '{c}': {v!r}")
            if "category" in columns and row.get("category", "").strip() and \
                    row["category"].strip().lower() not in CATEGORIES:
                problems.append(f"line {line_no}: unknown category {row['category']!r} "
                                f"(use one of: {', '.join(sorted(CATEGORIES))})")
            row["_line"] = line_no
            rows.append(row)
    return rows, problems


def duplicates(rows):
    """Exact duplicates, and the same Zomi entry with different English meanings."""
    problems = []
    seen = Counter((r["zomi"].strip().lower(), r["english"].strip().lower()) for r in rows)
    for (z, e), n in seen.items():
        if n > 1:
            problems.append(f"'{z}' = '{e}' appears {n} times (exact duplicate)")
    meanings = defaultdict(set)
    for r in rows:
        meanings[r["zomi"].strip().lower()].add(r["english"].strip())
    for z, es in meanings.items():
        if len(es) > 1:
            problems.append(f"'{z}' has {len(es)} meanings: {sorted(es)}  (fine if intended)")
    return problems


def fix(path: Path, columns: list[str], rows):
    clean, seen = [], set()
    for r in rows:
        row = {c: " ".join(r.get(c, "").split()) for c in columns}   # trim + collapse spaces
        key = (row["zomi"].lower(), row["english"].lower())
        if row["zomi"] and row["english"] and key not in seen:
            seen.add(key)
            clean.append(row)
    clean.sort(key=lambda r: r["zomi"].lower())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(clean)
    return len(rows) - len(clean)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix", action="store_true", help="trim spaces, remove exact duplicates and empty rows, sort")
    args = ap.parse_args()

    all_zomi = defaultdict(list)
    for name, columns in FILES.items():
        path = DATA / name
        rows, problems = load(path, columns)
        if name != "translation_pairs.csv":
            problems += duplicates(rows)
            for r in rows:
                all_zomi[r["zomi"].strip().lower()].append((name, r["english"].strip()))
        print(f"\n{name}: {len(rows)} rows")
        if "category" in columns and rows:
            counts = Counter((r.get("category") or "-").strip().lower() for r in rows)
            print("  categories: " + ", ".join(f"{k} {v}" for k, v in counts.most_common()))
        for p in problems[:30]:
            print("  ⚠", p)
        if len(problems) > 30:
            print(f"  ... and {len(problems) - 30} more")
        if not problems and rows:
            print("  ✓ no problems")
        if args.fix and rows:
            removed = fix(path, columns, rows)
            print(f"  fixed: cleaned and sorted ({removed} rows removed)")

    # glossary wins over dictionary: warn when they disagree
    print("\nGlossary vs dictionary:")
    conflicts = [(z, v) for z, v in all_zomi.items()
                 if {n for n, _ in v} == {"glossary.csv", "dictionary.csv"} and len({e.lower() for _, e in v}) > 1]
    for z, v in conflicts:
        print(f"  ⚠ '{z}': " + "; ".join(f"{n} says '{e}'" for n, e in v) + "  (glossary will be used)")
    if not conflicts:
        print("  ✓ no conflicts")


if __name__ == "__main__":
    main()