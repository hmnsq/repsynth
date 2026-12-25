# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""Resources (PRF-01, PRF-02, PRF-05, GLB-02).

PRF-01: every run step is measured: wall time, peak resident memory of the whole process tree (sampled from
/proc), and peak growth of disk use on the file system holding the repository (sampled with statvfs).
PRF-02: the disk budget is a configuration value (ops/budget.yaml, working value 8 GB). Before each step the
runner estimates the step's need from the peaks recorded for it earlier (an estimate, labelled as such, on a
first run), and a step that does not fit the free disk or the budget is not run: it is reported with why.
GLB-02: steps marked heavy take an exclusive lock, so only one heavy build runs at a time on the machine,
whichever process started it.

Measurements are of this machine and this run; they are never presented as figures of another machine."""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import yaml

from .records import ROOT

MB = 1024 * 1024
BUDGET_FILE = ROOT / "ops" / "budget.yaml"
DEFAULTS = {
    "disk_budget_gb": 8.0,          # PRF-02 working value
    "disk_reserve_gb": 1.0,         # always left free for records, logs and the system
    "first_run_estimate_gb": 0.5,   # need assumed for a step never measured before (labelled estimate)
    "heavy_containers": ["repsynth-qemu", "repsynth-gnu", "repsynth-os", "repsynth-hdl", "repsynth-isb"],
    "heavy_patterns": ["make ", "ninja ", "docker build", "configure", "cargo install", "pip install"],
    "sample_seconds": 0.5,
}


def budget(root: Path = ROOT) -> dict:
    cfg = dict(DEFAULTS)
    f = root / "ops" / "budget.yaml"
    if f.exists():
        loaded = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        cfg.update({k: v for k, v in loaded.items() if not k.startswith("_")})
    return cfg


def disk_free_bytes(path: Path = ROOT) -> int:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize


def _children_of(pid: int) -> set[int]:
    """All descendants of pid, from /proc/<n>/stat parent links."""
    parent: dict[int, int] = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat", "rb") as f:
                data = f.read()
            # the command name is in parentheses and may contain spaces
            rest = data[data.rfind(b")") + 2:].split()
            parent[int(d)] = int(rest[1])
        except (OSError, ValueError, IndexError):
            continue
    out, frontier = set(), [pid]
    while frontier:
        p = frontier.pop()
        for c, pp in parent.items():
            if pp == p and c not in out:
                out.add(c)
                frontier.append(c)
    return out


def _rss_bytes(pid: int) -> int:
    try:
        with open(f"/proc/{pid}/statm", "rb") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return 0


def _container_memory(cidfile: Path | None) -> int:
    """Resident memory of a running container from its cgroup (v2, systemd or cgroupfs driver), or 0."""
    if not cidfile or not cidfile.exists():
        return 0
    cid = cidfile.read_text().strip()
    if not cid:
        return 0
    for base in (f"/sys/fs/cgroup/system.slice/docker-{cid}.scope", f"/sys/fs/cgroup/docker/{cid}"):
        for name in ("memory.peak", "memory.current"):
            try:
                return int(Path(base, name).read_text().strip())
            except (OSError, ValueError):
                continue
    return 0


class Sampler:
    """Samples the process tree's total resident memory (and a container's cgroup memory when the step runs in
    one) and the file system's used space."""

    def __init__(self, pid: int, path: Path, interval: float, cidfile: Path | None = None):
        self.pid, self.path, self.interval, self.cidfile = pid, path, interval, cidfile
        self.container_peak = 0
        self.peak_rss = 0
        self.free_start = disk_free_bytes(path)
        self.free_min = self.free_start
        self.samples = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            self.sample()
            self._stop.wait(self.interval)

    def sample(self):
        pids = {self.pid} | _children_of(self.pid)
        rss = sum(_rss_bytes(p) for p in pids)
        self.peak_rss = max(self.peak_rss, rss)
        self.container_peak = max(self.container_peak, _container_memory(self.cidfile))
        self.free_min = min(self.free_min, disk_free_bytes(self.path))
        self.samples += 1

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join(timeout=5)


def run_measured(cmd: list[str], cwd: Path, log_path: Path, echo=print, root: Path = ROOT,
                 cidfile: Path | None = None) -> tuple[int, dict]:
    """Run cmd, stream its output to echo and log_path, and measure it (PRF-01). For a step run in a container,
    pass the --cidfile path so the container's cgroup memory is sampled too."""
    cfg = budget(root)
    t0 = time.time()
    with open(log_path, "w", encoding="utf-8") as fh:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        with Sampler(p.pid, root, float(cfg["sample_seconds"]), cidfile) as s:
            for line in p.stdout:
                echo("    " + line.rstrip("\n"))
                fh.write(line)
            _, status, ru = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
        s.sample()
    free_end = disk_free_bytes(root)
    res = {
        "wall_time_s": round(time.time() - t0, 2),
        "peak_memory_mb": round(max(s.peak_rss, ru.ru_maxrss * 1024, s.container_peak) / MB, 1),
        "memory_scope": "container cgroup" if s.container_peak else "process tree",
        "peak_disk_mb": round(max(0, s.free_start - s.free_min) / MB, 1),
        "disk_delta_mb": round((s.free_start - free_end) / MB, 1),
        "disk_free_before_mb": round(s.free_start / MB, 1),
        "disk_free_after_mb": round(free_end / MB, 1),
        "samples": s.samples,
        "method": ("memory: sum of resident set sizes of the step's process tree sampled from /proc every "
                   f"{cfg['sample_seconds']} s, and the largest child's ru_maxrss; disk: peak growth of used space on the "
                   "file system holding the repository (statvfs), which includes any other writer on that file system"),
    }
    return p.returncode, res


# ---------------------------------------------------------------- PRF-02: estimates and the budget check


def recorded_peak_disk_mb(step_key: str, root: Path = ROOT) -> float | None:
    """The largest peak disk growth recorded for this step key, or None if never measured."""
    best = None
    for f in (root / "records").glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        r = d.get("resources") or {}
        res = d.get("results")
        if isinstance(res, dict) and res.get("step_key") == step_key and "peak_disk_mb" in r:
            best = max(best or 0.0, float(r["peak_disk_mb"]))
    return best


def check_budget(step_key: str, root: Path = ROOT) -> dict:
    """Decide whether a step fits: its need (recorded peak, or a labelled estimate) against free disk minus the
    reserve, and against the configured budget."""
    cfg = budget(root)
    need = recorded_peak_disk_mb(step_key, root)
    basis = "recorded peak" if need is not None else "estimate (first run, not measured)"
    if need is None:
        need = float(cfg["first_run_estimate_gb"]) * 1024
    free = disk_free_bytes(root) / MB
    reserve = float(cfg["disk_reserve_gb"]) * 1024
    budget_mb = float(cfg["disk_budget_gb"]) * 1024
    fits_free = need <= free - reserve
    fits_budget = need <= budget_mb
    return {"step_key": step_key, "need_mb": round(need, 1), "basis": basis, "free_mb": round(free, 1),
            "reserve_mb": reserve, "budget_mb": budget_mb, "fits": fits_free and fits_budget,
            "why": ("" if fits_free and fits_budget else
                    ("needs %.0f MB but only %.0f MB is free above the %.0f MB reserve" % (need, free - reserve, reserve)
                     if not fits_free else "needs %.0f MB, over the %.0f MB budget" % (need, budget_mb)))}


def is_heavy(container: str, cmd: str, root: Path = ROOT) -> bool:
    cfg = budget(root)
    return container in cfg["heavy_containers"] or any(p in cmd for p in cfg["heavy_patterns"])


@contextmanager
def heavy_lock(root: Path = ROOT, echo=print):
    """GLB-02: one heavy build at a time. Every process using this repository's runner shares the lock."""
    lock = root / ".cache" / "heavy.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            echo("    waiting: another heavy build holds .cache/heavy.lock (GLB-02, one heavy build at a time)")
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            fh.write(str(os.getpid()))
            fh.flush()
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def report_free_disk(root: Path = ROOT) -> str:
    cfg = budget(root)
    free = disk_free_bytes(root) / MB
    return (f"disk: {free:.0f} MB free on the file system holding {root.name}; budget {cfg['disk_budget_gb']} GB, "
            f"reserve {cfg['disk_reserve_gb']} GB (ops/budget.yaml)")
