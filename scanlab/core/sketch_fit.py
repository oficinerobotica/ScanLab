# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (c) 2026 OficineRobotica
"""Lines, arcs, circles and splines along the chains of a section.

A chain of noisy points becomes a *profile*: a list of elements, each the
simplest shape that stays within the tolerance of its points.

* A closed chain that is a circle within the tolerance is one circle.
* Otherwise, from the start, the longest run of points that a line fits
  and the longest run an arc fits are measured (galloping, then a binary
  search); the longer wins, a line on a tie. Points that neither fits for
  long enough gather into a cubic B-spline.
* Closed chains start at their sharpest corner, so no element is cut in
  two by where the chain happened to start.
* Neighbouring elements then meet exactly: two lines at their
  intersection, a line and an arc or two arcs where they cross, or, when
  their directions agree (tangent), where they touch.

The constraints are only the safe ones: ends coincident, or tangent where
the directions agree, and optionally horizontal and vertical lines. No
dimension is ever added: the user adds the ones that matter in Sketcher.
None of them can be redundant: a tangent join replaces the coincident
one, and two lines never get a tangent.

The user's edits (another kind for an element, two elements merged) are
replayed with ``edit_kind`` and ``merge``; elements are named by the
index of their first point, which a recompute of the same section keeps.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np
import numpy.typing as npt

from scanlab.core.section import Chain

Array = npt.NDArray[np.float64]

KINDS = ("line", "arc", "circle", "spline")
#: Kinds the user can give an element of an open run.
EDIT_KINDS = ("line", "arc", "spline")

#: Scan noise is smoothed along the chain over this many tolerances.
SMOOTH_TOLERANCES = 5.0
#: Shortest element, in tolerances (shorter runs go into a spline).
MIN_LENGTH_TOLERANCES = 10.0
#: An arc needs this many points and this sweep (radians).
ARC_MIN_POINTS = 5
ARC_MIN_SWEEP = np.radians(15.0)
#: A line is taken over an arc that reaches at most this much further.
LINE_PREFERENCE = 0.8
#: An arc sweeping more than this is not an arc but a circle.
ARC_MAX_SWEEP = np.radians(350.0)
#: An arc or spline this short (tolerances) beside a line is a corner
#: the smoothing rounded (the smoothing reaches three widths each way).
CORNER_TOLERANCES = 6.0 * SMOOTH_TOLERANCES
#: An arc whose ends are this close in angle (radians) is empty.
SAME_ANGLE = 1e-9
#: Elements shorter than this many tolerances once joined are dropped.
DEGENERATE_TOLERANCES = 0.5
#: Cleanups may leave the scanned points this many tolerances off.
CLEANUP_TOLERANCES = 2.0
#: Neighbours turning less than this run in line.
IN_LINE_ANGLE = np.radians(4.0)
#: Directions within this angle may be tangent at a join (see
#: ``tangent``); the scan's noise turns short arcs that much.
TANGENT_ANGLE = np.radians(15.0)
#: Lines within this angle of the axes are horizontal or vertical.
AXIS_ANGLE = np.radians(1.5)
#: A join may move an end by this many tolerances, or by this share of
#: the shorter element (an arc's tangent point can be far from where the
#: segmentation cut).
JOIN_TOLERANCES = 8.0
JOIN_SHARE = 0.25
#: Fits leave out this many tolerances of length at each end of a run,
#: at most this share of it.
TRIM_TOLERANCES = 10.0
TRIM_MOST = 0.2
#: Most poles of a spline, and its degree.
SPLINE_MAX_POLES = 40
SPLINE_DEGREE = 3


class ProfileError(ValueError):
    """An edit that can't be made (no such element, nothing to merge)."""


@dataclass
class Element:
    """One sketch geometry along points ``start`` to ``end`` of a profile.

    ``first`` and ``last`` are its ends in the direction of the chain; an
    arc runs counter-clockwise when ``ccw`` (Sketcher's arcs always do,
    so a clockwise arc swaps its ends there).
    """

    kind: str
    start: int
    end: int
    first: Array
    last: Array
    center: Array = field(default_factory=lambda: np.zeros(2))
    radius: float = 0.0
    ccw: bool = True
    poles: Array = field(default_factory=lambda: np.zeros((0, 2)))
    knots: Array = field(default_factory=lambda: np.zeros(0))
    deviation: float = 0.0  #: largest distance of its points
    tangent_next: bool = False  #: joins the next element tangentially

    def direction_at(self, at_end: bool) -> Array:
        """Unit direction of travel at the first or the last end."""
        if self.kind == "line":
            return _unit(self.last - self.first)
        if self.kind in ("arc", "circle"):
            point = self.last if at_end else self.first
            radial = _unit(point - self.center)
            turn = np.array([-radial[1], radial[0]])
            return turn if self.ccw else -turn
        poles = self.poles
        return _unit(poles[-1] - poles[-2] if at_end else poles[1]
                     - poles[0])

    def sample(self, count: int = 32) -> Array:
        """Points along the element, for drawing (closed for a circle)."""
        if self.kind == "line":
            return np.vstack((self.first, self.last))
        if self.kind == "circle":
            t = np.linspace(0.0, 2.0 * np.pi, count + 1)
            return self.center + self.radius * np.column_stack(
                (np.cos(t), np.sin(t)))
        if self.kind == "arc":
            a0, sweep = self.angles()
            t = a0 + np.linspace(0.0, sweep, count)
            return self.center + self.radius * np.column_stack(
                (np.cos(t), np.sin(t)))
        return bspline_points(self.poles, self.knots,
                              np.linspace(0.0, 1.0, count * 2))

    @property
    def length(self) -> float:
        """Length along the element."""
        if self.kind == "line":
            return float(np.linalg.norm(self.last - self.first))
        if self.kind == "circle":
            return float(2.0 * np.pi * self.radius)
        if self.kind == "arc":
            return float(abs(self.angles()[1]) * self.radius)
        steps = np.diff(self.sample(), axis=0)
        return float(np.sum(np.linalg.norm(steps, axis=1)))

    def angles(self) -> tuple[float, float]:
        """Angle of ``first`` and the signed sweep to ``last`` (arcs)."""
        f = self.first - self.center
        la = self.last - self.center
        a0 = float(np.arctan2(f[1], f[0]))
        a1 = float(np.arctan2(la[1], la[0]))
        sweep = (a1 - a0) % (2.0 * np.pi)
        if sweep < SAME_ANGLE or sweep > 2.0 * np.pi - SAME_ANGLE:
            return a0, 0.0  # ends together: nothing left of the arc
        return a0, (sweep if self.ccw else sweep - 2.0 * np.pi)


@dataclass
class Profile:
    """The elements of one chain; ``points`` repeat the first if closed."""

    points: Array
    closed: bool
    elements: list[Element]
    smoothed: Array  #: the points with the scan's noise taken off

    @property
    def deviation(self) -> float:
        """Largest distance of a point from its element."""
        return max((e.deviation for e in self.elements), default=0.0)


@dataclass(frozen=True)
class Constraint:
    """A Sketcher constraint between elements (indices in the sketch).

    ``kind``: "Coincident", "Tangent", "Horizontal" or "Vertical". For the
    two-element kinds, ``first_end`` and ``second_end`` are True for the
    element's ``last`` end.
    """

    kind: str
    first: int
    first_end: bool = False
    second: int = -1
    second_end: bool = False


# ------------------------------------------------------------- profiles
def fit_profile(chain: Chain, tolerance: float) -> Profile:
    """The elements along ``chain`` within ``tolerance``.

    Where elements start and end is decided on the chain smoothed (see
    ``smooth``); each element is then fitted to the points as scanned.
    """
    points = np.asarray(chain.points, dtype=np.float64)
    smoothed = smooth(points, chain.closed, SMOOTH_TOLERANCES * tolerance)
    if chain.closed:
        circle = _try_circle(points, smoothed, tolerance)
        if circle is not None:
            return Profile(_ring(points), True, [circle], _ring(smoothed))
        # Start inside the straightest stretch, so no corner or arc is
        # cut in two by where the chain happened to start.
        first = _flattest(smoothed, tolerance)
        points = _ring(np.roll(points, -first, axis=0))
        smoothed = _ring(np.roll(smoothed, -first, axis=0))
    profile = Profile(points, chain.closed, [], smoothed)
    profile.elements = [_fit_run(profile, kind, s, e, tolerance)
                        for kind, s, e in _segment(smoothed, tolerance)]
    if chain.closed and len(profile.elements) > 1:
        # The stretch the chain starts in is now two elements: one.
        _rotate(profile, profile.elements[-1].start)
    _merge_neighbours(profile, tolerance)
    join(profile, tolerance)
    if _absorb_slivers(profile, tolerance):
        join(profile, tolerance)
    # A join can shrink another element: until none is left (each pass
    # removes one at least).
    while _drop_degenerate(profile, tolerance):
        join(profile, tolerance)
    if profile.closed and len(profile.elements) == 1:
        _close_alone(profile)
    return profile


def _close_alone(profile: Profile) -> None:
    """A closed profile of one element: a circle, or nothing to draw."""
    alone = profile.elements[0]
    if alone.kind == "circle":
        return
    if alone.kind == "arc":
        start = alone.center + np.array([alone.radius, 0.0])
        profile.elements = [replace(alone, kind="circle", first=start,
                                    last=start.copy(), ccw=True)]
    else:
        profile.elements = []


def _drop_degenerate(profile: Profile, tolerance: float) -> bool:
    """Give elements the joins shrank to nothing to their neighbour.

    Such an element can't be drawn, and Sketcher's solver can turn its
    neighbours inside out to keep it. True if any was.
    """
    elements = profile.elements
    smallest = DEGENERATE_TOLERANCES * tolerance
    changed = False
    i = 0
    while len(elements) > 1 and i < len(elements):
        e = elements[i]
        if e.kind == "circle" or e.length >= smallest:
            i += 1
            continue
        if i > 0:
            before = elements[i - 1]
            elements[i - 1:i + 1] = [_fit_run(profile, before.kind,
                                              before.start, e.end,
                                              tolerance)]
        else:
            after = elements[1]
            elements[0:2] = [_fit_run(profile, after.kind, e.start,
                                      after.end, tolerance)]
        changed = True
    return changed


def _absorb_slivers(profile: Profile, tolerance: float) -> bool:
    """Give the line before (or after) lines a join left too short.

    Too short: under half the shortest element. True if any was.
    """
    elements = profile.elements
    shortest = 0.5 * MIN_LENGTH_TOLERANCES * tolerance
    changed = False
    i = 0
    while len(elements) > 2 and i < len(elements):
        e = elements[i]
        if e.kind != "line" or np.linalg.norm(e.last - e.first) >= shortest:
            i += 1
            continue
        if i > 0 and elements[i - 1].kind == "line" and _line_fits(
                profile, elements[i - 1].start, e.end, tolerance):
            before = elements[i - 1]
            elements[i - 1:i + 1] = [_fit_run(profile, "line", before.start,
                                              e.end, tolerance)]
        elif i + 1 < len(elements) and elements[i + 1].kind == "line" and (
                _line_fits(profile, e.start, elements[i + 1].end,
                           tolerance)):
            after = elements[i + 1]
            elements[i:i + 2] = [_fit_run(profile, "line", e.start,
                                          after.end, tolerance)]
        else:
            i += 1
            continue
        changed = True
    return changed


def _ring(points: Array) -> Array:
    return np.vstack((points, points[:1]))


def edit_kind(profile: Profile, start: int, kind: str,
              tolerance: float) -> None:
    """Make the element that starts at point ``start`` a ``kind``."""
    if kind not in EDIT_KINDS:
        raise ProfileError(f"unknown kind {kind}")
    index = _element_at(profile, start)
    old = profile.elements[index]
    if old.kind == "circle":
        raise ProfileError("a circle keeps its kind")
    profile.elements[index] = _fit_run(profile, kind, old.start, old.end,
                                       tolerance)
    join(profile, tolerance)


def merge(profile: Profile, start: int, tolerance: float) -> None:
    """Merge the element starting at ``start`` with the next one."""
    index = _element_at(profile, start)
    elements = profile.elements
    if index + 1 >= len(elements):
        raise ProfileError("there is no next element to merge with")
    a, b = elements[index], elements[index + 1]
    kind = a.kind if a.kind == b.kind else best_kind(
        profile.smoothed[a.start:b.end + 1], tolerance)
    elements[index:index + 2] = [_fit_run(profile, kind, a.start, b.end,
                                          tolerance)]
    join(profile, tolerance)


def best_kind(points: Array, tolerance: float) -> str:
    """The simplest kind that fits ``points`` within ``tolerance``."""
    if _line_deviation(points) <= tolerance:
        return "line"
    if len(points) >= ARC_MIN_POINTS and _arc_ok(points, tolerance):
        return "arc"
    return "spline"


def _element_at(profile: Profile, start: int) -> int:
    for i, element in enumerate(profile.elements):
        if element.start == start:
            return i
    raise ProfileError(f"no element starts at point {start}")


def smooth(points: Array, closed: bool, width: float) -> Array:
    """``points`` averaged along the chain with a Gaussian of ``width``.

    Takes the scanner's noise off without moving corners by more than
    about ``width``; their exact place comes back from the joins. The
    ends of an open chain stay where they are.
    """
    if width <= 0 or len(points) < 3:
        return points
    ring = np.vstack((points, points[:1])) if closed else points
    lengths = np.concatenate(([0.0], np.cumsum(np.linalg.norm(
        np.diff(ring, axis=0), axis=1))))
    total = lengths[-1]
    at = lengths[:len(points)]
    result = np.empty_like(points)
    reach = 3.0 * width
    for i, here in enumerate(at):
        gap = at - here
        if closed:
            gap = (gap + total / 2.0) % total - total / 2.0
            near = np.abs(gap) <= reach
        else:
            # Shrink the window near the ends so they don't move.
            side = min(reach, here, total - here)
            near = np.abs(gap) <= side
        weights = np.exp(-0.5 * (gap[near] / width) ** 2)
        result[i] = weights @ points[near] / weights.sum()
    return result


# ----------------------------------------------------------- segmenting
def _segment(points: Array, tolerance: float) -> list[tuple[str, int, int]]:
    """(kind, start, end) runs covering ``points``, ends shared."""
    last = len(points) - 1
    lengths = np.concatenate(([0.0], np.cumsum(np.linalg.norm(
        np.diff(points, axis=0), axis=1))))
    shortest = MIN_LENGTH_TOLERANCES * tolerance
    runs: list[tuple[str, int, int]] = []
    free = -1  # start of points no line or arc takes, if any
    s = 0
    while s < last:
        line_end = _reach(points, s, 1,
                          lambda p: _line_deviation(p) <= tolerance)
        arc_end = _reach(points, s, ARC_MIN_POINTS - 1,
                         lambda p: _arc_fits(p, tolerance))
        if not _arc_ok(points[s:arc_end + 1], tolerance):
            arc_end = s
        line_share = (lengths[line_end] - lengths[s]) / max(
            lengths[arc_end] - lengths[s], 1e-12)
        kind, end = ("line", line_end) if line_share >= LINE_PREFERENCE else (
            "arc", arc_end)
        if end > s and lengths[end] - lengths[s] >= shortest:
            if free >= 0:
                runs.append(("spline", free, s))
                free = -1
            runs.append((kind, s, end))
            s = end
        else:
            free = s if free < 0 else free
            s += 1
    if free >= 0:
        runs.append(("spline", free, last))
    return runs


def _reach(points: Array, start: int, least: int, fits: object) -> int:
    """Last index ``e`` with ``points[start:e + 1]`` fitting (else start).

    ``least`` is the smallest number of steps worth trying.
    """
    test = fits  # Callable[[Array], bool]
    last = len(points) - 1
    good = start + least
    if good > last or not test(points[start:good + 1]):  # type: ignore
        return start
    step = 1
    while good < last:
        trial = min(good + step, last)
        if not test(points[start:trial + 1]):  # type: ignore[operator]
            bad = trial
            while bad - good > 1:
                middle = (good + bad) // 2
                if test(points[start:middle + 1]):  # type: ignore
                    good = middle
                else:
                    bad = middle
            return good
        good = trial
        step *= 2
    return good


def _merge_neighbours(profile: Profile, tolerance: float) -> None:
    """Tidy the segmentation where the noise cut it up.

    Neighbours that one line fits become a line (when they nearly run
    in line, the scanned points may be twice the tolerance off); two
    arcs that one arc fits become that arc. A short arc or spline
    between two lines that meet at a corner is the corner rounded by
    the smoothing, and the lines take it over.
    """
    elements, smoothed = profile.elements, profile.smoothed
    i = 0
    while i + 1 < len(elements):
        a, b = elements[i], elements[i + 1]
        kind = _merged_kind(profile, a, b, tolerance)
        if kind:
            elements[i:i + 2] = [_fit_run(profile, kind, a.start, b.end,
                                          tolerance)]
        else:
            i += 1
    corner = CORNER_TOLERANCES * tolerance

    def is_corner(e: Element) -> bool:
        return e.kind != "line" and _run_length(
            smoothed, e.start, e.end) <= corner

    def take_corners() -> None:
        i = 0
        while len(elements) > 1 and i < len(elements):
            middle = elements[i]
            if not is_corner(middle):
                i += 1
                continue
            before = elements[i - 1] if i > 0 else None
            after = elements[i + 1] if i + 1 < len(elements) else None
            lines = [e for e in (before, after) if e is not None
                     and e.kind == "line"]
            if before is not None and after is not None and len(lines) == 2:
                if _angle(before, after) <= IN_LINE_ANGLE:
                    i += 1  # a real bump between two lines in line: keep it
                    continue
                split = _corner_index(profile, before, middle, after)
                if not (_line_fits(profile, before.start, split, tolerance)
                        and _line_fits(profile, split, after.end, tolerance)):
                    i += 1
                    continue
                elements[i - 1:i + 2] = [
                    _fit_run(profile, "line", before.start, split, tolerance),
                    _fit_run(profile, "line", split, after.end, tolerance)]
            elif before is None and after is not None and after.kind == (
                    "line") and _line_fits(profile, 0, after.end, tolerance):
                # Rounded by the smoothing at the start of an open chain.
                elements[0:2] = [_fit_run(profile, "line", 0, after.end,
                                          tolerance)]
            elif after is None and before is not None and before.kind == (
                    "line") and _line_fits(profile, before.start, middle.end,
                                           tolerance):
                elements[i - 1:] = [_fit_run(profile, "line", before.start,
                                             middle.end, tolerance)]
            else:
                i += 1

    take_corners()
    if profile.closed and len(elements) >= 3 and is_corner(elements[-1]):
        # The corner where the closed profile starts: start one element
        # earlier, so that it has neighbours on both sides.
        _rotate(profile, elements[-2].start)
        smoothed = profile.smoothed
        take_corners()


def _corner_index(profile: Profile, before: Element, middle: Element,
                  after: Element) -> int:
    """The point of ``middle`` nearest where the two lines meet."""
    meet = _line_line(before, after)
    if not meet:
        return (middle.start + middle.end) // 2
    run = profile.points[middle.start:middle.end + 1]
    nearest = int(np.argmin(np.linalg.norm(run - meet[0], axis=1)))
    return middle.start + min(max(nearest, 1), len(run) - 2)


def _line_fits(profile: Profile, start: int, end: int,
               tolerance: float) -> bool:
    """True when one line keeps scanned points within the cleanup limit.

    The points ``start`` to ``end``, within twice the tolerance.
    """
    return _line_deviation(profile.points[start:end + 1]) <= (
        CLEANUP_TOLERANCES * tolerance)


def _merged_kind(profile: Profile, a: Element, b: Element,
                 tolerance: float) -> str:
    """"line" or "arc" when one such element fits ``a`` and ``b``."""
    if "circle" in (a.kind, b.kind):
        return ""
    run = profile.smoothed[a.start:b.end + 1]
    if _line_deviation(run) <= tolerance or (
            _angle(a, b) <= IN_LINE_ANGLE
            and _line_fits(profile, a.start, b.end, tolerance)):
        return "line"
    if a.kind == b.kind == "arc" and _arc_ok(run, tolerance):
        return "arc"
    return ""


def _rotate(profile: Profile, shift: int) -> None:
    """Start a closed profile at point ``shift``, an element's start."""
    count = len(profile.points) - 1
    profile.points = _ring(np.roll(profile.points[:-1], -shift, axis=0))
    profile.smoothed = _ring(np.roll(profile.smoothed[:-1], -shift,
                                     axis=0))
    for element in profile.elements:
        start = (element.start - shift) % count
        element.end = start + element.end - element.start
        element.start = start
    profile.elements.sort(key=lambda e: e.start)


def _angle(a: Element, b: Element) -> float:
    """Angle between the end direction of ``a`` and the start of ``b``."""
    cosine = float(np.dot(a.direction_at(True), b.direction_at(False)))
    return float(np.arccos(np.clip(cosine, -1.0, 1.0)))


def _run_length(points: Array, start: int, end: int) -> float:
    return float(np.sum(np.linalg.norm(np.diff(points[start:end + 1],
                                               axis=0), axis=1)))


def _flattest(points: Array, tolerance: float) -> int:
    """Index of the point where a closed chain turns the least."""
    step = max(3.0 * MIN_LENGTH_TOLERANCES * tolerance, 1e-9)
    lengths = np.concatenate(([0.0], np.cumsum(np.linalg.norm(
        np.diff(np.vstack((points, points[:1])), axis=0), axis=1))))
    total = lengths[-1]
    at = lengths[:-1]
    ahead = np.searchsorted(lengths, (at + step) % total) % len(points)
    behind = np.searchsorted(lengths, (at - step) % total) % len(points)
    before = _units(points - points[behind])
    after = _units(points[ahead] - points)
    turn = 1.0 - np.sum(before * after, axis=1)
    return int(np.argmin(turn))


# ---------------------------------------------------------------- fits
def _fit_run(profile: Profile, kind: str, start: int, end: int,
             tolerance: float) -> Element:
    """An element of ``kind`` fitted to points ``start`` to ``end``.

    A spline follows the smoothed points (through the noise it would
    wiggle); lines and arcs are fitted to the points as scanned.
    """
    run = profile.points[start:end + 1]
    core = _trimmed(run, TRIM_TOLERANCES * tolerance)
    if kind == "arc" and len(run) >= 3:
        try:
            arc = _arc(run, *fit_circle(core), start, end)
            if arc.deviation > CLEANUP_TOLERANCES * tolerance and len(
                    core) < len(run):
                whole = _arc(run, *fit_circle(run), start, end)
                arc = min(arc, whole, key=lambda e: e.deviation)
            return arc
        except ValueError:
            kind = "line"
    if kind == "spline" and len(run) >= SPLINE_DEGREE + 1:
        poles, knots = fit_spline(profile.smoothed[start:end + 1],
                                  tolerance)
        deviation = _spline_deviation(run, poles, knots)
        return Element("spline", start, end, poles[0].copy(),
                       poles[-1].copy(), poles=poles, knots=knots,
                       deviation=deviation)
    line = _line(run, core, start, end)
    if line.deviation > CLEANUP_TOLERANCES * tolerance and len(core) < len(
            run):
        line = min(line, _line(run, run, start, end),
                   key=lambda e: e.deviation)
    return line


def _trimmed(run: Array, trim: float) -> Array:
    """``run`` without ``trim`` of length at each end (at most a fifth).

    Near its ends a run holds points of its neighbour, which the greedy
    segmentation took while they were within the tolerance, and corners
    the smoothing rounded: fits leave them out.
    """
    lengths = np.concatenate(([0.0], np.cumsum(np.linalg.norm(
        np.diff(run, axis=0), axis=1))))
    cut = min(trim, lengths[-1] * TRIM_MOST)
    keep = (lengths >= cut) & (lengths <= lengths[-1] - cut)
    return run[keep] if np.count_nonzero(keep) >= ARC_MIN_POINTS else run


def _line(run: Array, core: Array, start: int, end: int) -> Element:
    center = core.mean(axis=0)
    direction = _line_direction(core)
    if np.dot(run[-1] - run[0], direction) < 0:
        direction = -direction

    def on_line(p: Array) -> Array:
        return center + np.dot(p - center, direction) * direction

    normal = np.array([-direction[1], direction[0]])
    deviation = float(np.max(np.abs((run - center) @ normal)))
    return Element("line", start, end, on_line(run[0]), on_line(run[-1]),
                   deviation=deviation)


def _arc(run: Array, center: Array, radius: float, start: int,
         end: int) -> Element:
    sweep = _sweep(run, center)

    def on_circle(p: Array) -> Array:
        return center + radius * _unit(p - center)

    deviation = float(np.max(np.abs(
        np.linalg.norm(run - center, axis=1) - radius)))
    return Element("arc", start, end, on_circle(run[0]), on_circle(run[-1]),
                   center=center, radius=radius, ccw=sweep > 0,
                   deviation=deviation)


def _try_circle(points: Array, smoothed: Array,
                tolerance: float) -> Element | None:
    if len(points) < ARC_MIN_POINTS:
        return None
    try:
        center, radius = fit_circle(points)
    except ValueError:
        return None

    def off(p: Array) -> float:
        return float(np.max(np.abs(np.linalg.norm(p - center, axis=1)
                                   - radius)))

    deviation = off(points)
    if off(smoothed) > tolerance or abs(_sweep(
            _ring(smoothed), center)) < ARC_MAX_SWEEP:
        return None
    start = center + np.array([radius, 0.0])
    return Element("circle", 0, len(points), start, start, center=center,
                   radius=radius, deviation=deviation)


def _line_direction(points: Array) -> Array:
    centred = points - points.mean(axis=0)
    _, _, axes = np.linalg.svd(centred, full_matrices=False)
    return axes[0]


def _line_deviation(points: Array) -> float:
    """Largest distance of ``points`` from their best line."""
    if len(points) <= 2:
        return 0.0
    centred = points - points.mean(axis=0)
    direction = _line_direction(points)
    normal = np.array([-direction[1], direction[0]])
    return float(np.max(np.abs(centred @ normal)))


def fit_circle(points: Array) -> tuple[Array, float]:
    """Centre and radius of the best circle through 2D ``points``.

    An algebraic fit (Kåsa) to start, then Gauss-Newton on the geometric
    distances. ValueError when the points are on a line.
    """
    p = np.asarray(points, dtype=np.float64)
    shift = p.mean(axis=0)
    q = p - shift
    scale = float(np.max(np.linalg.norm(q, axis=1))) or 1.0
    q = q / scale
    a = np.column_stack((q, np.ones(len(q))))
    b = np.sum(q * q, axis=1)
    solution, _, rank, _ = np.linalg.lstsq(a, b, rcond=None)
    if rank < 3:
        raise ValueError("the points lie on a line")
    center = solution[:2] / 2.0
    r2 = solution[2] + center @ center
    if not np.isfinite(r2) or r2 <= 0 or np.linalg.norm(center) > 1e4:
        raise ValueError("the points lie on a line")
    radius = float(np.sqrt(r2))
    for _ in range(10):
        offsets = q - center
        distances = np.linalg.norm(offsets, axis=1)
        if np.any(distances == 0):
            break
        jacobian = np.column_stack((-offsets / distances[:, None],
                                    -np.ones(len(q))))
        residual = distances - radius
        delta, *_ = np.linalg.lstsq(jacobian, -residual, rcond=None)
        center = center + delta[:2]
        radius += float(delta[2])
        if np.linalg.norm(delta) < 1e-12:
            break
    if not np.isfinite(radius) or radius <= 0 or np.linalg.norm(
            center) > 1e4:
        raise ValueError("the points lie on a line")
    return center * scale + shift, radius * scale


def _sweep(points: Array, center: Array) -> float:
    """Signed angle the points turn through around ``center``."""
    offsets = points - center
    angles = np.unwrap(np.arctan2(offsets[:, 1], offsets[:, 0]))
    return float(angles[-1] - angles[0])


def _arc_fits(points: Array, tolerance: float) -> bool:
    """True when a circle fits ``points`` within ``tolerance``, one way.

    The test that grows a run; ``_arc_ok`` judges the result.
    """
    try:
        center, radius = fit_circle(points)
    except ValueError:
        return False
    distances = np.linalg.norm(points - center, axis=1)
    if np.max(np.abs(distances - radius)) > tolerance:
        return False
    offsets = points - center
    angles = np.unwrap(np.arctan2(offsets[:, 1], offsets[:, 0]))
    sweep = abs(float(angles[-1] - angles[0]))
    # The points must go round one way, not back and forth.
    return bool(sweep <= ARC_MAX_SWEEP and np.sum(
        np.abs(np.diff(angles))) <= 1.2 * sweep + 1e-9)


def _arc_ok(points: Array, tolerance: float) -> bool:
    """True when ``points`` make an arc.

    It fits them, turns enough, and a line wouldn't fit them as well.
    """
    if len(points) < ARC_MIN_POINTS or not _arc_fits(points, tolerance):
        return False
    center, _ = fit_circle(points)
    return bool(abs(_sweep(points, center)) >= ARC_MIN_SWEEP
                and _line_deviation(points) > tolerance)


# ------------------------------------------------------------- splines
def _clamped_knots(poles: int, degree: int = SPLINE_DEGREE) -> Array:
    inner = np.linspace(0.0, 1.0, poles - degree + 1)
    return np.concatenate((np.zeros(degree), inner, np.ones(degree)))


def bspline_basis(knots: Array, parameters: Array,
                  degree: int = SPLINE_DEGREE) -> Array:
    """Basis matrix (parameters, poles) of a B-spline (Cox-de Boor)."""
    t = np.asarray(parameters, dtype=np.float64)
    count = len(knots) - degree - 1
    basis = np.zeros((len(t), len(knots) - 1))
    for i in range(len(knots) - 1):
        basis[:, i] = (knots[i] <= t) & (t < knots[i + 1])
    # The last parameter belongs to the last non-empty span.
    last_span = np.flatnonzero(knots[:-1] < knots[1:])[-1]
    basis[t >= knots[-1], last_span] = 1.0
    for k in range(1, degree + 1):
        nxt = np.zeros((len(t), len(knots) - 1 - k))
        for i in range(len(knots) - 1 - k):
            left = knots[i + k] - knots[i]
            right = knots[i + k + 1] - knots[i + 1]
            if left > 0:
                nxt[:, i] += (t - knots[i]) / left * basis[:, i]
            if right > 0:
                nxt[:, i] += (knots[i + k + 1] - t) / right * basis[:, i + 1]
        basis = nxt
    return basis[:, :count]


def bspline_points(poles: Array, knots: Array, parameters: Array) -> Array:
    """Points of a cubic B-spline at ``parameters`` in [0, 1]."""
    return bspline_basis(knots, parameters) @ poles


def _chord_parameters(points: Array) -> Array:
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    t = np.concatenate(([0.0], np.cumsum(steps)))
    return t / t[-1] if t[-1] > 0 else np.linspace(0.0, 1.0, len(points))


def fit_spline(points: Array, tolerance: float) -> tuple[Array, Array]:
    """Poles and knots of a cubic B-spline through the ends of ``points``.

    The fewest poles (from four) that keep every point within
    ``tolerance``, by least squares with the ends fixed.
    """
    p = np.asarray(points, dtype=np.float64)
    t = _chord_parameters(p)
    most = max(SPLINE_DEGREE + 1, min(SPLINE_MAX_POLES, len(p)))
    best: tuple[Array, Array] | None = None
    for count in range(SPLINE_DEGREE + 1, most + 1):
        knots = _clamped_knots(count)
        basis = bspline_basis(knots, t)
        poles = np.zeros((count, 2))
        poles[0], poles[-1] = p[0], p[-1]
        inner = basis[:, 1:-1]
        target = p - np.outer(basis[:, 0], p[0]) - np.outer(basis[:, -1],
                                                            p[-1])
        solution, *_ = np.linalg.lstsq(inner, target, rcond=None)
        poles[1:-1] = solution
        best = (poles, knots)
        if _spline_deviation(p, poles, knots) <= tolerance:
            break
    assert best is not None  # nosec B101  # the loop runs at least once
    return best


def _spline_deviation(points: Array, poles: Array, knots: Array) -> float:
    fitted = bspline_points(poles, knots, _chord_parameters(points))
    return float(np.max(np.linalg.norm(points - fitted, axis=1)))


# --------------------------------------------------------------- joins
def join(profile: Profile, tolerance: float) -> None:
    """Make neighbouring elements meet exactly (see the module doc)."""
    elements = profile.elements
    pairs = list(zip(elements, elements[1:]))
    if profile.closed and len(elements) > 1:
        pairs.append((elements[-1], elements[0]))
    limit = JOIN_TOLERANCES * tolerance
    for a, b in pairs:
        a.tangent_next = False
        if a is b:
            continue
        if a.kind == "circle" or b.kind == "circle":
            continue
        shared = profile.smoothed[a.end]
        a.tangent_next = tangent(a, b, tolerance)
        reach = max(limit, JOIN_SHARE * min(a.length, b.length))
        point = _join_point(a, b, shared, a.tangent_next, reach)
        arc = a if a.kind == "arc" else b if b.kind == "arc" else None
        if arc is not None:  # exactly on (one) arc
            point = arc.center + arc.radius * _unit(point - arc.center)
        _move_end(a, point, at_end=True)
        _move_end(b, point, at_end=False)


def tangent(a: Element, b: Element, tolerance: float) -> bool:
    """True when ``a`` runs smoothly into ``b`` (never two lines).

    A line and an arc are tangent when the line passes within the
    tolerance of touching the circle, two arcs when their circles touch
    within it; their directions must agree roughly at the join too.
    """
    if "spline" in (a.kind, b.kind) or a.kind == b.kind == "line":
        return False
    if _angle(a, b) > TANGENT_ANGLE:
        return False
    if a.kind == "line" or b.kind == "line":
        line, arc = (a, b) if a.kind == "line" else (b, a)
        gap = float(np.linalg.norm(_foot(line, arc.center) - arc.center))
        return abs(gap - arc.radius) <= tolerance
    between = float(np.linalg.norm(a.center - b.center))
    return min(abs(between - (a.radius + b.radius)),
               abs(between - abs(a.radius - b.radius))) <= tolerance


def _join_point(a: Element, b: Element, shared: Array, smooth: bool,
                limit: float) -> Array:
    kinds = {a.kind, b.kind}
    if "spline" in kinds:
        return shared
    candidates: list[Array] = []
    if kinds == {"line"}:
        candidates = _line_line(a, b)
    elif kinds == {"line", "arc"}:
        line, arc = (a, b) if a.kind == "line" else (b, a)
        if smooth:
            candidates = [_foot(line, arc.center)]
        else:
            candidates = _line_circle(line, arc)
    else:
        if smooth:
            candidates = _circle_touch(a, b, shared)
        else:
            candidates = _circle_circle(a, b)
    near = [c for c in candidates if np.linalg.norm(c - shared) <= limit]
    if not near:
        return shared
    return min(near, key=lambda c: float(np.linalg.norm(c - shared)))


def _move_end(element: Element, point: Array, at_end: bool) -> None:
    if element.kind == "spline":
        element.poles[-1 if at_end else 0] = point
    if at_end:
        element.last = np.array(point, dtype=np.float64)
    else:
        element.first = np.array(point, dtype=np.float64)


def _foot(line: Element, point: Array) -> Array:
    direction = _unit(line.last - line.first)
    return line.first + np.dot(point - line.first, direction) * direction


def _line_line(a: Element, b: Element) -> list[Array]:
    da, db = a.last - a.first, b.last - b.first
    cross = da[0] * db[1] - da[1] * db[0]
    if abs(cross) < 1e-12 * max(np.dot(da, da), np.dot(db, db), 1e-12):
        return []
    offset = b.first - a.first
    s = (offset[0] * db[1] - offset[1] * db[0]) / cross
    return [a.first + s * da]


def _line_circle(line: Element, arc: Element) -> list[Array]:
    foot = _foot(line, arc.center)
    distance = float(np.linalg.norm(foot - arc.center))
    if distance > arc.radius:
        return [foot]  # just missed: the closest point
    half = float(np.sqrt(arc.radius ** 2 - distance ** 2))
    direction = _unit(line.last - line.first)
    return [foot + half * direction, foot - half * direction]


def _circle_circle(a: Element, b: Element) -> list[Array]:
    between = b.center - a.center
    d = float(np.linalg.norm(between))
    if d == 0.0:
        return []
    along = (a.radius ** 2 - b.radius ** 2 + d * d) / (2.0 * d)
    h2 = a.radius ** 2 - along ** 2
    base = a.center + along * between / d
    if h2 <= 0:
        return [base]
    h = float(np.sqrt(h2))
    across = np.array([-between[1], between[0]]) / d
    return [base + h * across, base - h * across]


def _circle_touch(a: Element, b: Element, shared: Array) -> list[Array]:
    """Where two tangent circles touch (on the line of their centres)."""
    between = b.center - a.center
    if not np.any(between):
        return []
    axis = _unit(between)
    return [a.center + a.radius * axis, a.center - a.radius * axis]


# --------------------------------------------------------- constraints
def constraints(profiles: list[Profile],
                axis_lines: bool = True) -> list[Constraint]:
    """The safe constraints of ``profiles``, elements numbered in order."""
    result: list[Constraint] = []
    base = 0
    for profile in profiles:
        elements = profile.elements
        count = len(elements)
        pairs = [(i, i + 1) for i in range(count - 1)]
        if profile.closed and count > 1:
            pairs.append((count - 1, 0))
        for i, j in pairs:
            kind = "Tangent" if elements[i].tangent_next else "Coincident"
            result.append(Constraint(kind, base + i, True, base + j, False))
        if axis_lines:
            for i, element in enumerate(elements):
                axis = _axis_of(element)
                if axis:
                    result.append(Constraint(axis, base + i))
        base += count
    return result


def _axis_of(element: Element) -> str:
    """"Horizontal" or "Vertical" for a line close to an axis, else ""."""
    if element.kind != "line":
        return ""
    d = _unit(element.last - element.first)
    if abs(d[1]) <= np.sin(AXIS_ANGLE):
        return "Horizontal"
    if abs(d[0]) <= np.sin(AXIS_ANGLE):
        return "Vertical"
    return ""


def counts(profiles: list[Profile]) -> dict[str, int]:
    """How many elements of each kind."""
    tally = dict.fromkeys(KINDS, 0)
    for profile in profiles:
        for element in profile.elements:
            tally[element.kind] += 1
    return tally


def copy_profile(profile: Profile) -> Profile:
    """A copy whose elements can be edited without touching the original."""
    return Profile(profile.points, profile.closed,
                   [replace(e, first=e.first.copy(), last=e.last.copy(),
                            poles=e.poles.copy())
                    for e in profile.elements], profile.smoothed)


# --------------------------------------------------------------- tools
def _unit(vector: Array) -> Array:
    length = float(np.linalg.norm(vector))
    return vector / length if length > 0 else vector


def _units(vectors: Array) -> Array:
    lengths = np.linalg.norm(vectors, axis=1)
    lengths[lengths == 0] = 1.0
    return vectors / lengths[:, None]
