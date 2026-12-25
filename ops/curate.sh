#!/usr/bin/env bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
# R1.3 (hybrid): rewrite runner paths (tools/scrub_paths.py), then untrack the paths listed in
# release/EXCLUDE.txt and record what was left out in release/EXCLUDED.sha256. Files stay on disk.
# Idempotent. Run from the repository root; commit the result.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
python3 tools/scrub_paths.py
mapfile -t pats < <(grep -vE '^\s*(#|$)' release/EXCLUDE.txt)
mapfile -t files < <(git ls-files -- "${pats[@]}")
if [ "${#files[@]}" -gt 0 ]; then
  { echo "# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0"
    echo "# sha256  path   (left out of the public tree by ops/curate.sh; kept in the private evidence bundle)"
    sha256sum -- "${files[@]}"; } > release/EXCLUDED.sha256
  git rm -q --cached -- "${files[@]}"
fi
printf '%s\n' "${pats[@]}" | sed 's#^#/#' > .git/info/exclude.curate
grep -qxF -f .git/info/exclude.curate .git/info/exclude 2>/dev/null || cat .git/info/exclude.curate >> .git/info/exclude
git add release/ tools/scrub_paths.py ops/curate.sh
PATHRE='(^|[^A-Za-z0-9_.~$/-])/(home|root|tmp|Users|mnt|media)/'
if git ls-files -z | xargs -0 grep -lIE "$PATHRE" -- ; then echo "curate: absolute paths remain" >&2; exit 1; fi
echo "curate: done; ${#files[@]} files left out; no absolute path in the tracked tree"
