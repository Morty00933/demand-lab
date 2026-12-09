"""Opt-in PPE episodes within one durable track, with explicit recovery evidence.

Unknown or occluded observations cannot prove compliance. The module never links
different tracks or source sessions, and never changes raw model verdicts.
"""

import math
import time
import uuid
from collections import OrderedDict

POLICY = "demo-v1"
FACTORS = ("mask", "hairnet")
VIOLATIONS = frozenset(("missing", "incorrect", "pulled_down"))


def confident_compliance(kind, observation):
    head = observation.get("head_box")
    if (
        not isinstance(head, (list, tuple))
        or len(head) != 4
        or any(type(v) not in (int, float) or not math.isfinite(v) for v in head)
        or head[2] - head[0] < 16
        or head[3] - head[1] < 20
    ):
        return False
    field, good, bad = (
        ("mask_scores", "ok", "violation")
        if kind == "mask"
        else ("hairnet_scores", "present", "missing")
    )
    scores = observation.get(field)
    if not isinstance(scores, dict):
        return False
    values = [scores.get(good), scores.get(bad), scores.get("unassessable")]
    if any(
        type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1
        for v in values
    ):
        return False
    if kind == "mask" and (
        observation.get("face_visible") is not True
        or observation.get("mask_detection") != "ok"
    ):
        return False
    return values[0] >= 0.9 and values[1] <= 0.05 and values[2] <= 0.1


class FactorEpisodes:
    def __init__(
        self,
        *,
        limit=4096,
        idle_seconds=60.0,
        compliance_frames=3,
        compliance_seconds=2.0,
        maximum_compliance_gap=1.5,
        clock=time.monotonic,
    ):
        if (
            type(limit) is not int
            or not 2 <= limit <= 4096
            or type(compliance_frames) is not int
            or not 3 <= compliance_frames <= 30
            or any(
                type(v) not in (int, float) or not math.isfinite(v)
                for v in (idle_seconds, compliance_seconds, maximum_compliance_gap)
            )
            or not 10 <= idle_seconds <= 3600
            or not 2 <= compliance_seconds <= 30
            or not 0.25 <= maximum_compliance_gap <= 2
        ):
            raise ValueError("Invalid factor episode bounds")
        self.limit, self.idle_seconds, self.clock = limit, idle_seconds, clock
        self.compliance_frames, self.compliance_seconds = (
            compliance_frames,
            compliance_seconds,
        )
        self.maximum_compliance_gap = maximum_compliance_gap
        self.states = OrderedDict()
        self.opened = self.closed = self.evicted = self.expired = 0

    def prune(self):
        now = self.clock()
        for key in [
            key
            for key, state in self.states.items()
            if now - state["seen"] >= self.idle_seconds
        ]:
            del self.states[key]
            self.expired += 1
        while len(self.states) > self.limit:
            self.states.popitem(last=False)
            self.evicted += 1

    def touch(self, ident):
        """Visible tracks keep an episode alive even while PPE is unassessable."""
        self.prune()
        now = self.clock()
        for kind in FACTORS:
            key = (ident, kind)
            if key in self.states:
                self.states[key]["seen"] = now
                self.states.move_to_end(key)

    @staticmethod
    def _fields(state):
        if state["episode"] is None:
            return {}
        return {
            "factor_episode_policy": POLICY,
            "factor_episode_id": state["episode"],
            "factor_episode_start": state["start"],
            "factor_episode_observed_start": state["observed_start"],
        }

    def observe(self, ident, *, sequence, media_time, observed_at, observations):
        """Process all PPE crops of one track/frame together; violation wins.

        Observations are (verdict, diagnostics) pairs. Repeated calls for the
        same frame cannot count as multiple independent compliance frames.
        """
        if (
            not isinstance(ident, str)
            or not ident
            or len(ident) > 512
            or type(sequence) is not int
            or sequence < 0
            or any(
                type(v) not in (int, float) or not math.isfinite(v)
                for v in (media_time, observed_at)
            )
            or media_time < 0
            or observed_at <= 0
        ):
            raise ValueError("Invalid factor observation identity/time")
        self.prune()
        observations = list(observations)
        if any(
            not isinstance(v, dict) or not isinstance(o, dict) for v, o in observations
        ):
            raise ValueError("Invalid factor observation payload")
        now = self.clock()
        result = {}
        for kind in FACTORS:
            key = (ident, kind)
            state = self.states.get(key)
            if state is None:
                state = {
                    "episode": None,
                    "start": None,
                    "observed_start": None,
                    "sequence": -1,
                    "media": -1.0,
                    "good_first": None,
                    "good_last": None,
                    "good_count": 0,
                    "seen": now,
                    "classification": None,
                }
                self.states[key] = state
            if sequence < state["sequence"] or media_time < state["media"]:
                raise ValueError(
                    "Factor observations must increase within a source session"
                )
            state["seen"] = now
            self.states.move_to_end(key)
            violation = any(
                verdict.get(kind) in VIOLATIONS for verdict, _ in observations
            )
            compliant = bool(observations) and all(
                confident_compliance(kind, o) for _, o in observations
            )
            classification = (
                "violation" if violation else "compliant" if compliant else "unknown"
            )
            if sequence == state["sequence"]:
                if classification != state["classification"]:
                    raise ValueError(
                        "Conflicting crops for an already-processed factor frame"
                    )
                result[kind] = self._fields(state)
                continue
            if violation:
                state["good_first"] = state["good_last"] = None
                state["good_count"] = 0
                if state["episode"] is None:
                    state["episode"] = uuid.uuid4().hex
                    state["start"], state["observed_start"] = media_time, observed_at
                    self.opened += 1
            elif compliant:
                if (
                    state["good_last"] is None
                    or media_time - state["good_last"] > self.maximum_compliance_gap
                ):
                    state["good_first"], state["good_count"] = media_time, 0
                state["good_last"] = media_time
                state["good_count"] += 1
                if (
                    state["episode"] is not None
                    and state["good_count"] >= self.compliance_frames
                    and media_time - state["good_first"] >= self.compliance_seconds
                ):
                    state["episode"] = None
                    self.closed += 1
            else:
                state["good_first"] = state["good_last"] = None
                state["good_count"] = 0
            state["sequence"], state["media"] = sequence, media_time
            state["classification"] = classification
            result[kind] = self._fields(state)
        self.prune()
        return result

    def snapshot(self):
        self.prune()
        return {
            "enabled": True,
            "policy": POLICY,
            "states": len(self.states),
            "state_limit": self.limit,
            "open_states": sum(s["episode"] is not None for s in self.states.values()),
            "opened": self.opened,
            "closed_after_compliance": self.closed,
            "evicted": self.evicted,
            "expired": self.expired,
            "compliance_frames": self.compliance_frames,
            "compliance_seconds": self.compliance_seconds,
            "independent_quality_accepted": False,
        }


def demo():
    engine = FactorEpisodes(clock=lambda: 0)
    good = {
        "head_box": [0, 0, 40, 50],
        "mask_scores": {"ok": 0.97, "violation": 0.02, "unassessable": 0.01},
        "face_visible": True,
        "mask_detection": "ok",
    }
    states = []
    for i, obs in enumerate(
        [({"mask": "missing"}, {}), ({}, {}), ({}, good), ({}, good), ({}, good)]
    ):
        flags = engine.observe(
            "track-A", sequence=i, media_time=i, observed_at=i + 1, observations=[obs]
        )
        states.append(bool(flags["mask"]))
    return {
        "open_by_frame": states,
        "closed": engine.snapshot()["closed_after_compliance"],
    }
