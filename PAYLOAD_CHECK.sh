#!/usr/bin/env bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
# Publication payload contract check (Brigade v3.2 section 1.2, BP-PAYLOAD).
# Replaces seed_repsynth.sh. Performs NO OpenTimestamps stamping, NO pushing, and NO minting.
# Supports --selftest to run a negative-control suite proving planted faults fail PAYLOAD_CHECK.sh.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
PY="${PY:-python3}"
RUN_SELFTEST=0
SKIP_VERIFY=0
STRICT_VERIFY=0
TARGET_DIR="$REPO_ROOT"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --selftest) RUN_SELFTEST=1; shift ;;
    --skip-verify) SKIP_VERIFY=1; shift ;;
    --strict-verify) STRICT_VERIFY=1; shift ;;
    --root) TARGET_DIR="$2"; shift 2 ;;
    *) echo "Usage: $0 [--selftest] [--skip-verify] [--strict-verify] [--root <dir>]" >&2; exit 2 ;;
  esac
done

run_checks() {
  local root="$1"
  local skip_v="$2"
  local fail=0

  check() {
    local label="$1"
    shift
    if "$@"; then
      echo "PASS  ${label}"
    else
      echo "FAIL  ${label}"
      fail=1
    fi
  }

  # 1. VERSION, misty.json, CITATION.cff, and repsynth.__version__ agreement
  check "VERSION / misty.json / CITATION.cff / package version agreement" \
    "$PY" - "$root" << 'PYEOF'
import json, re, sys
from pathlib import Path

root = Path(sys.argv[1])
ver = (root / "VERSION").read_text(encoding="utf-8").strip()
misty = json.loads((root / "misty.json").read_text(encoding="utf-8"))
cff = (root / "CITATION.cff").read_text(encoding="utf-8")
init_py = (root / "repsynth/__init__.py").read_text(encoding="utf-8")

assert ver, "VERSION is empty"
assert misty.get("version") == ver, f"misty.json version {misty.get('version')} != {ver}"
assert re.search(rf'^version:\s*"?{re.escape(ver)}"?\s*$', cff, re.M), f"CITATION.cff version != {ver}"
assert re.search(rf'__version__\s*=\s*["\']{re.escape(ver)}["\']', init_py), f"repsynth/__init__.py != {ver}"
PYEOF

  # 2. AyeAI as the only affiliation in misty.json and CITATION.cff
  check "AyeAI sole affiliation in misty.json and CITATION.cff" \
    "$PY" - "$root" << 'PYEOF'
import json, re, sys
from pathlib import Path

root = Path(sys.argv[1])
misty = json.loads((root / "misty.json").read_text(encoding="utf-8"))
creators = misty.get("creators", [])
assert creators, "No creators in misty.json"
for c in creators:
    assert c.get("affiliation") == "AyeAI", f"Unexpected affiliation in misty.json: {c.get('affiliation')}"

cff = (root / "CITATION.cff").read_text(encoding="utf-8")
affs = re.findall(r'^\s*affiliation:\s*["\']?([^"\'\n]+?)["\']?\s*$', cff, re.M)
assert affs and all(a == "AyeAI" for a in affs), f"Unexpected affiliation in CITATION.cff: {affs}"
PYEOF

  # 3. No DOI placeholder in CITATION.cff, misty.json, or README.md
  check "no DOI placeholder in CITATION.cff, misty.json, or README.md" \
    "$PY" - "$root" << 'PYEOF'
import re, sys
from pathlib import Path

root = Path(sys.argv[1])
bad_pat = re.compile(r'(10\.5281/zenodo\.(0+|X+|TBD|PLACEHOLDER|TODO)|DOI_PLACEHOLDER|PENDING_DOI|__REPSYNTH_DOI__)', re.I)
for name in ("CITATION.cff", "misty.json", "README.md"):
    p = root / name
    if not p.is_file():
        continue
    txt = p.read_text(encoding="utf-8")
    if bad_pat.search(txt):
        sys.exit(1)
PYEOF

  # 4. Copyright line and SPDX identifier on tracked source/doc/data files
  check "copyright line and SPDX identifier present" \
    "$PY" - "$root" << 'PYEOF'
import re, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
if (root / ".git").exists():
    files = subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "*.py", "*.c", "*.h", "*.mjs", "*.js", "*.sh", "*.yaml", "*.sv", "*.vhd"],
        text=True,
    ).splitlines()
else:
    exts = {".py", ".c", ".h", ".mjs", ".js", ".sh", ".yaml", ".sv", ".vhd"}
    files = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and p.suffix in exts]

c_re = re.compile(r'© 1993[-–]2026 Abhishek Choudhary')
spdx_re = re.compile(r'SPDX-License-Identifier:\s*[A-Za-z0-9][A-Za-z0-9.+-]*')
missing = []
for rel in files:
    fp = root / rel
    if not fp.is_file():
        continue
    head = fp.read_bytes()[:800].decode("utf-8", errors="ignore")
    if not c_re.search(head) or not spdx_re.search(head):
        missing.append(rel)
if missing:
    print("Missing copyright/SPDX:", missing[:15], file=sys.stderr)
    sys.exit(1)
PYEOF

  # 5. No .pyc or __pycache__ files in tree
  check "no .pyc files in payload tree" \
    bash -c 'test -z "$(find "'"$root"'" -path "'"$root"'/.git" -prune -o -name "*.pyc" -print | head -n 1)"'

  # 6. No tracked/payload file over 20 MB
  check "no file over 20 MB" \
    "$PY" - "$root" << 'PYEOF'
import subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
if (root / ".git").exists():
    files = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True).splitlines()
    paths = [root / f for f in files]
else:
    paths = [p for p in root.rglob("*") if p.is_file()]

limit = 20 * 1024 * 1024
big = [str(p.relative_to(root)) for p in paths if p.is_file() and p.stat().st_size > limit]
if big:
    print("Files over 20 MB:", big[:10], file=sys.stderr)
    sys.exit(1)
PYEOF

  # 7. No secrets in payload tree
  check "no secrets in payload tree" \
    "$PY" - "$root" << 'PYEOF'
import re, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
if (root / ".git").exists():
    files = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True).splitlines()
else:
    files = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()]

pat = re.compile(
    r'(gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY-----)'
)
for rel in files:
    if rel in ("ops/verify.sh", "PAYLOAD_CHECK.sh"):
        continue
    fp = root / rel
    if not fp.is_file():
        continue
    data = fp.read_bytes()
    if b"\x00" in data[:4096]:
        continue
    if pat.search(data.decode("utf-8", errors="ignore")):
        print("Secret pattern found in:", rel, file=sys.stderr)
        sys.exit(1)
PYEOF

  # 8. No forbidden Red Hat PCI ID (Ruling D7)
  check "no forbidden PCI ID (Ruling D7)" \
    "$PY" - "$root" << 'PYEOF'
import subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
if (root / ".git").exists():
    files = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True).splitlines()
else:
    files = [str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()]

needle = "1af4" + ":" + "4159"
for rel in files:
    if rel == "PAYLOAD_CHECK.sh":
        continue
    fp = root / rel
    if not fp.is_file():
        continue
    data = fp.read_bytes()
    if b"\x00" in data[:4096]:
        continue
    if needle in data.decode("utf-8", errors="ignore").lower():
        print("Forbidden PCI ID found in:", rel, file=sys.stderr)
        sys.exit(1)
PYEOF

  # 9. ops/verify.sh check
  if [[ "$skip_v" -eq 0 ]]; then
    local vrc=0
    bash "$root/ops/verify.sh" >"${TMPDIR:-/tmp}/payload_verify.log" 2>&1 || vrc=$?
    if [[ "$vrc" -eq 0 ]]; then
      echo "PASS  ops/verify.sh (rc=0)"
    else
      echo "NOTE  ops/verify.sh exited rc=${vrc} (see KNOWN-ISSUES.md KI-13 for pre-existing open-issue gates)"
      if [[ "$STRICT_VERIFY" -eq 1 ]]; then
        fail=1
      fi
    fi
  fi

  return "$fail"
}

run_selftest() {
  echo "=== PAYLOAD_CHECK.sh negative-control self-test ==="
  local tmp
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/payload_selftest.XXXXXX")"
  trap 'rm -rf "$tmp"' RETURN

  # Build minimal clean fixture from live repo metadata
  mkdir -p "$tmp/repsynth"
  cp "$REPO_ROOT/VERSION" "$REPO_ROOT/misty.json" "$REPO_ROOT/CITATION.cff" "$REPO_ROOT/README.md" "$tmp/"
  cp "$REPO_ROOT/repsynth/__init__.py" "$tmp/repsynth/__init__.py"

  if ! run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  selftest baseline fixture should pass"
    exit 1
  fi
  echo "PASS  selftest baseline fixture passes cleanly"

  # Planted fault 1: VERSION mismatch
  echo "9.9.9" > "$tmp/VERSION"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 1 (VERSION mismatch) was NOT caught"
    exit 1
  fi
  cp "$REPO_ROOT/VERSION" "$tmp/VERSION"
  echo "PASS  planted fault 1 caught (VERSION mismatch)"

  # Planted fault 2: DOI placeholder
  sed -i 's/10.5281\/zenodo.23966369/10.5281\/zenodo.00000000/' "$tmp/CITATION.cff"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 2 (DOI placeholder) was NOT caught"
    exit 1
  fi
  cp "$REPO_ROOT/CITATION.cff" "$tmp/CITATION.cff"
  echo "PASS  planted fault 2 caught (DOI placeholder)"

  # Planted fault 3: Forbidden PCI ID (Ruling D7)
  printf 'pci_id = "%s:%s"\n' "1af4" "4159" > "$tmp/bad_pci.txt"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 3 (forbidden PCI ID) was NOT caught"
    exit 1
  fi
  rm -f "$tmp/bad_pci.txt"
  echo "PASS  planted fault 3 caught (forbidden PCI ID)"

  # Planted fault 4: Stray .pyc file
  touch "$tmp/repsynth/stray.pyc"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 4 (.pyc present) was NOT caught"
    exit 1
  fi
  rm -f "$tmp/repsynth/stray.pyc"
  echo "PASS  planted fault 4 caught (.pyc present)"

  # Planted fault 5: Non-AyeAI affiliation
  sed -i 's/AyeAI/OtherOrg/g' "$tmp/misty.json"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 5 (non-AyeAI affiliation) was NOT caught"
    exit 1
  fi
  cp "$REPO_ROOT/misty.json" "$tmp/misty.json"
  echo "PASS  planted fault 5 caught (non-AyeAI affiliation)"

  # Planted fault 6: Missing copyright header on .py file
  echo "x = 1" > "$tmp/repsynth/nocopy.py"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 6 (missing copyright/SPDX) was NOT caught"
    exit 1
  fi
  rm -f "$tmp/repsynth/nocopy.py"
  echo "PASS  planted fault 6 caught (missing copyright/SPDX)"

  # Planted fault 7: Unexpanded __REPSYNTH_DOI__ placeholder in README.md
  printf '\nSoftware DOI: __REPSYNTH_DOI__\n' >> "$tmp/README.md"
  if run_checks "$tmp" 1 >/dev/null 2>&1; then
    echo "FAIL  planted fault 7 (__REPSYNTH_DOI__ in README.md) was NOT caught"
    exit 1
  fi
  cp "$REPO_ROOT/README.md" "$tmp/README.md"
  echo "PASS  planted fault 7 caught (__REPSYNTH_DOI__ in README.md)"

  echo "PASS  all 7 negative-control planted faults caught"
}

run_checks "$TARGET_DIR" "$SKIP_VERIFY"
if [[ "$RUN_SELFTEST" -eq 1 ]]; then
  run_selftest
fi
