# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
"""KAHLALI: a small file in app_dir() that survives restarts: the last few starts and the simulated crashes."""
import json
import logging
import os
import threading

log = logging.getLogger("cputemp")
KEEP = 5                                            # starts shown on the page


class History:
    def __init__(self, path):
        self._path, self._lock = path, threading.Lock()
        self._started = False
        self._d = {"crashes": 0, "last_crash_at": None, "pending": None, "runs": []}
        try:
            with open(path) as f:
                d = json.load(f)
            self._d = {"crashes": int(d["crashes"]), "last_crash_at": d["last_crash_at"], "pending": d["pending"],
                       "runs": list(d["runs"])[:KEEP]}
        except (OSError, ValueError, KeyError, TypeError):
            pass                                    # first run, or an unreadable file: start empty

    def _save(self):
        try:
            tmp = self._path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._d, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._path)
        except OSError as e:
            log.warning("cannot save %s: %s", self._path, e)

    def start_run(self, now):
        """This process has started. If a simulated crash was pending, this start is the one that followed it."""
        with self._lock:
            run = {"at": now, "reason": None, "count": None, "crash": None, "crash_at": None}
            if self._d["pending"]:
                run.update(crash=self._d["pending"]["n"], crash_at=self._d["pending"]["at"])
            self._d["pending"] = None
            self._d["runs"] = [run] + self._d["runs"][:KEEP - 1]
            self._started = True
            self._save()

    def note_restart(self, info):
        """The Kahlali message for this run. It can arrive a moment after the start, so this is called often."""
        with self._lock:
            run = self._d["runs"][0] if self._started and self._d["runs"] else None
            if not info or run is None or run["reason"] == info["reason"] and run["count"] == info["count"]:
                return
            run["reason"], run["count"] = info["reason"], info["count"]
            self._save()

    def note_crash(self, now):
        """The crash button was pressed. Returns the number of this crash."""
        with self._lock:
            self._d["crashes"] += 1
            self._d["last_crash_at"] = now
            self._d["pending"] = {"n": self._d["crashes"], "at": now}
            self._save()
            return self._d["crashes"]

    @property
    def crashes(self):
        return self._d["crashes"]

    @property
    def last_crash_at(self):
        return self._d["last_crash_at"]

    @property
    def runs(self):
        with self._lock:
            return [dict(r) for r in self._d["runs"]]
