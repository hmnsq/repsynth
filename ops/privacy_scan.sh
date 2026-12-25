#!/usr/bin/env bash
# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
# Release-gate privacy scan (E3-01 fallback, R1.6) over the tracked tree, including the members of
# tracked archives (zip, tar, tar.gz, tgz, nested one level and more). Checks: absolute host paths,
# email addresses (allowed: the project's noreply address and example.invalid), red/ zone paths,
# AI or model names, Drive identifiers, compiled Python and cache folders.
# Usage: bash ops/privacy_scan.sh [DIR]   (DIR: an unpacked release tree, scanned as the repository root
#        instead of git ls-files; its release/SCAN_ALLOW.txt applies)
#        bash ops/privacy_scan.sh --selftest   (plants one sample per check; every plant must be found)
# Exit 0 only when there are zero hits.
set -uo pipefail
# A host path starts after: line start, any character that cannot continue a path component, a URL scheme separator
# (a file URL naming a host directory), or a compiler-style flag letter group (include, library and system-include flags
# followed at once by a host directory). A path component that merely ends in a letter or "/" (a relative cache folder,
# a foreign directory under /var, a scratch folder) stays a relative or foreign path and is not a hit.
FLAGRE='-([A-Za-z]|isystem|idirafter|iquote)'
PATHRE="(^|[^A-Za-z0-9_.~\$/-]|:/{2}|(^|[^A-Za-z0-9_.~\$/-])${FLAGRE})/(home|root|tmp|Users|mnt|media)/"
EMAILRE='[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}'
EMAILOK='^(noreply@ayeai\.xyz|[^@]+@example\.invalid)$'
# the names are assembled from halves so this file does not itself name them (verify.sh gate)
AIRE="\\b(Cl""aude|Anthr""opic|Chat""GPT|Open""AI|Gr""ok|Gem""ini|Copi""lot|Co""dex|Ll""ama|Mis""tral)\\b"
DRIVERE='drive\.google\.com|docs\.google\.com|/d/[A-Za-z0-9_-]{25,}'
SELF="ops/privacy_scan.sh ops/verify.sh"

scan_dir() {  # $1 dir, $2 label prefix; prints "check<TAB>file" per hit
  local d=$1 p=$2
  ( cd "$d" && find . -type f ! -path './.git/*' -print0 ) | while IFS= read -r -d '' f; do
    f=${f#./}; local full="$d/$f" name="$p$f"
    case " $SELF " in *" $name "*) continue;; esac
    case "$f" in *.pyc|*/__pycache__/*|__pycache__/*|.cache/*|*/.cache/*) printf 'cache\t%s\n' "$name"; continue;; esac
    case "$f" in red/*|*/red/*) printf 'red-zone\t%s\n' "$name";; esac
    case "$f" in
      *.zip|*.tar|*.tar.gz|*.tgz|*.tar.xz)
        local t; t=$(mktemp -d)
        case "$f" in *.zip) unzip -qq -o "$full" -d "$t" 2>/dev/null;; *) tar -xf "$full" -C "$t" 2>/dev/null;; esac
        scan_dir "$t" "$name!/"; rm -rf "$t"; continue;;
    esac
    grep -qIE "$PATHRE" "$full" 2>/dev/null && printf 'path\t%s\n' "$name"
    grep -oIE "$EMAILRE" "$full" 2>/dev/null | grep -vqE "$EMAILOK" && printf 'email\t%s\n' "$name"
    grep -qIE "$AIRE" "$full" 2>/dev/null && printf 'ai-name\t%s\n' "$name"
    grep -qIE "$DRIVERE" "$full" 2>/dev/null && printf 'drive-id\t%s\n' "$name"
  done
}

scan_tree() {  # tracked files of the repository (copied to a temp dir so archives open the same way)
  local t; t=$(mktemp -d)
  git ls-files -z | xargs -0 -I{} cp --parents -- {} "$t"/ 2>/dev/null
  scan_dir "$t" ""; rm -rf "$t"
}

if [ "${1:-}" = "--selftest" ]; then
  t=$(mktemp -d); mkdir -p "$t/red/light-red" "$t/n" "$t/__pycache__"
  # one plant per leak class (plain is p.txt); n_* must NOT be found (relative or foreign paths)
  printf 'u file://%s/someone/f\n' /ho"me" > "$t/p_fileurl.txt"; printf 'cc -I%s/someone/inc\n' /ho"me" > "$t/p_I.txt"
  printf 'ld -L%s/someone/lib\n' /ro"ot" > "$t/p_L.txt"; printf 'ROOT=%s/someone/x\n' /tm"p" > "$t/p_kv.txt"
  printf 'p = "%s/someone/f"\n' /Us"ers" > "$t/p_quoted.txt"; printf 'cc -isystem%s/someone/i\n' /mn"t" > "$t/p_isystem.txt"
  printf 'a .cache/tmp/x b/var/tmp/y c scratch/home/z d/root/e\n' > "$t/n_rel.txt"
  printf 'x /ho%s/someone/f\n' me > "$t/p.txt"; printf 'a %s@%s.com\n' someone mail > "$t/e.txt"
  printf 'by %s\n' "Cl""aude" > "$t/a.txt"; printf 'https://dri%s/file/d/1%028d\n' ve.google.com 0 > "$t/g.txt"
  echo ok > "$t/red/light-red/r.txt"; : > "$t/__pycache__/m.pyc"
  printf 'b %s@%s.org\n' nested mail > "$t/n/inner.txt"; tar -czf "$t/n/inner.tar.gz" -C "$t/n" inner.txt
  (cd "$t/n" && zip -qq ../outer.zip inner.tar.gz); rm -rf "$t/n"
  printf 'ok %s\n' noreply@ayeai.xyz > "$t/allowed.txt"
  out=$(scan_dir "$t" ""); rm -rf "$t"; echo "$out"
  want="path p.txt|path p_fileurl.txt|path p_I.txt|path p_L.txt|path p_kv.txt|path p_quoted.txt|path p_isystem.txt|email e.txt|ai-name a.txt|drive-id g.txt|red-zone red/light-red/r.txt|cache __pycache__/m.pyc|email outer.zip!/inner.tar.gz!/inner.txt"
  miss=0; IFS='|'; for w in $want; do c=${w%% *}; f=${w#* }; printf '%s\n' "$out" | grep -qxF "$c	$f" || { echo "MISSED $w"; miss=1; }; done; unset IFS
  printf '%s\n' "$out" | grep -q 'n_rel.txt' && { echo "FALSE HIT n_rel.txt"; miss=1; }
  printf '%s\n' "$out" | grep -q 'allowed.txt' && { echo "FALSE HIT allowed.txt"; miss=1; }
  [ $miss = 0 ] && echo "selftest: every plant found, no false hit" ; exit $miss
fi

if [ -n "${1:-}" ]; then hits=$(scan_dir "$(cd "$1" && pwd)" ""); else hits=$(scan_tree); fi
ALLOWF=release/SCAN_ALLOW.txt; [ -n "${1:-}" ] && ALLOWF="$1/release/SCAN_ALLOW.txt"
if [ -f "$ALLOWF" ] && [ -n "$hits" ]; then
  allow=$(grep -vE '^\s*(#|$)' "$ALLOWF" | cut -f1,2)
  if [ -n "$allow" ]; then
    printf '%s\n' "$hits" | grep -xF -f <(printf '%s\n' "$allow") | sed 's/^/allowed\t/'
    hits=$(printf '%s\n' "$hits" | grep -vxF -f <(printf '%s\n' "$allow"))
  fi
fi
if [ -n "$hits" ]; then printf '%s\n' "$hits" | sort; echo "privacy_scan: $(printf '%s\n' "$hits" | wc -l) hits"; exit 1; fi
echo "privacy_scan: zero hits"
