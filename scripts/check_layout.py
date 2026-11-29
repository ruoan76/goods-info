from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ["apps", "governance", "db", "docs", "ops", "data", "reports", "vendor"]
missing = [name for name in EXPECTED if not (ROOT / name).is_dir()]
if missing:
    raise SystemExit(f"missing canonical directories: {missing}")
for path in ROOT.rglob("*.py"):
    if any(part in {"venv", "__pycache__"} for part in path.parts):
        continue
    text = path.read_text(errors="ignore")
    needle = "password=" + "Gm_" + "app_2026Pg"
    if needle in text:
        raise SystemExit(f"hard-coded database password: {path}")
print("layout checks passed")
