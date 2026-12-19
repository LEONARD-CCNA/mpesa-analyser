"""Small SVG charts for the report, drawn by hand so the report is one file that works offline.

Marks follow one set of specs: bars at most 24px thick with 4px rounded ends and square bases, 2px lines, hairline
grid, labels in text colours (never the series colour). Every mark carries a data-tip for the hover tooltip, and every
chart in the report also has a table, so no number is only reachable by hovering.
"""

from __future__ import annotations

import math
from html import escape

import pandas as pd


def kes(v: float, short: bool = False) -> str:
    v = float(v)
    if short:
        a = abs(v)
        if a >= 1_000_000:
            return f"{v / 1_000_000:.1f}M".replace(".0M", "M")
        if a >= 10_000:
            return f"{v / 1000:.0f}K"
        if a >= 1000:
            return f"{v / 1000:.1f}K".replace(".0K", "K")
    return f"{v:,.0f}"


def nice_ticks(top: float, count: int = 4) -> list[float]:
    if top <= 0:
        return [0, 1]
    raw = top / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    n = math.ceil(top / step)
    return [i * step for i in range(n + 1)]


def _bar_path(x, y, w, h, r=4, horizontal=False):
    """A bar with a rounded data end and a square base."""
    if h <= 0 or w <= 0:
        return ""
    if horizontal:  # grows right from x
        r = min(r, w, h / 2)
        return (f"M{x:.1f},{y:.1f}h{w - r:.1f}a{r},{r} 0 0 1 {r},{r}v{h - 2 * r:.1f}"
                f"a{r},{r} 0 0 1 {-r},{r}h{-(w - r):.1f}z")
    r = min(r, h, w / 2)  # grows up from the baseline at y + h
    return (f"M{x:.1f},{y + h:.1f}v{-(h - r):.1f}a{r},{r} 0 0 1 {r},{-r}h{w - 2 * r:.1f}"
            f"a{r},{r} 0 0 1 {r},{r}v{h - r:.1f}z")


def columns(groups: list[str], series: list[tuple[str, list[float], str]], *, height=240, width=720,
            notes: list[str] | None = None, label=None) -> str:
    """Grouped columns: one group per label, one column per series (name, values, css class)."""
    left, right, top, bottom = 52, 8, 14, 46
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max([max(v) if v else 0 for _, v, _ in series] + [1])
    ticks = nice_ticks(peak)
    ymax = ticks[-1]
    band = plot_w / max(len(groups), 1)
    gap = 2
    bar = min(24, (band * 0.6 - gap * (len(series) - 1)) / len(series))
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label or "")}">']
    for t in ticks:
        y = top + plot_h - t / ymax * plot_h
        cls = "axis" if t == 0 else "grid"
        out.append(f'<line class="{cls}" x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{kes(t, short=True)}</text>')
    for i, g in enumerate(groups):
        cx = left + band * (i + 0.5)
        total = bar * len(series) + gap * (len(series) - 1)
        for j, (name, values, cls) in enumerate(series):
            v = values[i]
            h = v / ymax * plot_h
            x = cx - total / 2 + j * (bar + gap)
            tip = escape(f"{g}: {name} KES {kes(v)}" + (f" ({notes[i]})" if notes and notes[i] else ""))
            out.append(f'<path class="{cls}" d="{_bar_path(x, top + plot_h - h, bar, h)}" data-tip="{tip}"/>')
            out.append(f'<rect class="hit" x="{x - 1:.1f}" y="{top:.1f}" width="{bar + 2:.1f}" height="{plot_h:.1f}" data-tip="{tip}"/>')
        out.append(f'<text class="tick" x="{cx:.1f}" y="{top + plot_h + 18:.1f}" text-anchor="middle">{escape(g)}</text>')
        if notes and notes[i]:
            out.append(f'<text class="tick faint" x="{cx:.1f}" y="{top + plot_h + 33:.1f}" text-anchor="middle">{escape(notes[i])}</text>')
    out.append("</svg>")
    return "".join(out)


def ranked_bars(rows: list[tuple[str, float]], *, label=None) -> str:
    """Horizontal bars, largest first, one colour, value at the tip. HTML rather than SVG, so the text stays
    readable at any width."""
    peak = max([v for _, v in rows] + [1])
    out = [f'<div class="bars" role="img" aria-label="{escape(label or "")}">']
    for name, v in rows:
        tip = escape(f"{name}: KES {kes(v)}")
        out.append(f'<div class="bar-row" data-tip="{tip}"><span class="bar-name">{escape(name)}</span>'
                   f'<span class="bar-track"><span class="bar" style="width:{max(v / peak * 100, 0.6):.2f}%">'
                   f'<span class="bar-value">{kes(v)}</span></span></span></div>')
    out.append("</div>")
    return "".join(out)


def balance_line(series: pd.Series, *, width=720, height=230, label=None) -> str:
    """Daily closing balance with a soft area under it and the lowest day marked."""
    left, right, top, bottom = 52, 16, 18, 28
    plot_w, plot_h = width - left - right, height - top - bottom
    values = series.to_numpy(dtype=float)
    lo_v = min(values.min(), 0)
    ticks = nice_ticks(values.max())
    ymax = ticks[-1]
    n = len(values)

    def xy(i, v):
        return left + (i / max(n - 1, 1)) * plot_w, top + plot_h - (v - lo_v) / (ymax - lo_v) * plot_h

    pts = [xy(i, v) for i, v in enumerate(values)]
    line = "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    base = top + plot_h - (0 - lo_v) / (ymax - lo_v) * plot_h
    area = line + f"L{pts[-1][0]:.1f},{base:.1f}L{pts[0][0]:.1f},{base:.1f}Z"
    out = [f'<svg class="chart line-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label or "")}">']
    for t in ticks:
        y = top + plot_h - (t - lo_v) / (ymax - lo_v) * plot_h
        out.append(f'<line class="{"axis" if t == 0 else "grid"}" x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{kes(t, short=True)}</text>')
    # month starts along the bottom
    for i, day in enumerate(series.index):
        if day.day == 1:
            x = pts[i][0]
            out.append(f'<text class="tick" x="{x:.1f}" y="{height - 8}" text-anchor="middle">{day:%b}</text>')
    out.append(f'<path class="area" d="{area}"/><path class="line" d="{line}"/>')
    low = int(values.argmin())
    lx, ly = pts[low]
    out.append(f'<circle class="dot" cx="{lx:.1f}" cy="{ly:.1f}" r="4.5"/>')
    anchor = "start" if lx < width / 2 else "end"
    dx = 10 if anchor == "start" else -10
    out.append(f'<text class="value halo" x="{lx + dx:.1f}" y="{max(ly - 14, top + 10):.1f}" text-anchor="{anchor}">Lowest: KES {kes(values[low])}, '
               f'{series.index[low]:%d %b}</text>')
    # data for the crosshair: x positions and labels
    data = ";".join(f"{x:.1f}|{y:.1f}|{d:%a %d %b}: KES {kes(v)}" for (x, y), d, v in zip(pts, series.index, values))
    out.append(f'<rect class="hit crosshair" x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" data-points="{escape(data)}"/>')
    out.append(f'<line class="cross" x1="0" x2="0" y1="{top}" y2="{top + plot_h}" visibility="hidden"/>')
    out.append('<circle class="cross-dot" r="4.5" cx="0" cy="0" visibility="hidden"/>')
    out.append("</svg>")
    return "".join(out)


def weekday_columns(weekdays: pd.DataFrame, *, width=720, height=200, label=None) -> str:
    """Average spending per weekday; the busiest day in the series colour, the rest in grey."""
    left, right, top, bottom = 52, 8, 14, 28
    plot_w, plot_h = width - left - right, height - top - bottom
    values = weekdays["mean"].tolist()
    ticks = nice_ticks(max(values + [1]))
    ymax = ticks[-1]
    band = plot_w / 7
    busiest = values.index(max(values))
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label or "")}">']
    for t in ticks:
        y = top + plot_h - t / ymax * plot_h
        out.append(f'<line class="{"axis" if t == 0 else "grid"}" x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">{kes(t, short=True)}</text>')
    for i, (day, v) in enumerate(zip(weekdays.index, values)):
        cx = left + band * (i + 0.5)
        h = v / ymax * plot_h
        tip = escape(f"{day}s: KES {kes(v)} on an average day")
        out.append(f'<path class="{"s1" if i == busiest else "muted"}" d="{_bar_path(cx - 12, top + plot_h - h, 24, h)}" data-tip="{tip}"/>')
        out.append(f'<rect class="hit" x="{cx - band / 2:.1f}" y="{top}" width="{band:.1f}" height="{plot_h}" data-tip="{tip}"/>')
        out.append(f'<text class="tick" x="{cx:.1f}" y="{height - 8}" text-anchor="middle">{day[:3]}</text>')
        if i == busiest:
            out.append(f'<text class="value" x="{cx:.1f}" y="{top + plot_h - h - 6:.1f}" text-anchor="middle">{kes(v)}</text>')
    out.append("</svg>")
    return "".join(out)


def split_bar(parts: list[tuple[str, float, str]], *, width=720, label=None) -> str:
    """One whole split into parts (name, value, css class), each part's share printed inside when it fits."""
    total = sum(v for _, v, _ in parts) or 1
    gap, h = 2, 28
    out = [f'<svg class="chart" viewBox="0 0 {width} {h}" role="img" aria-label="{escape(label or "")}">']
    x = 0.0
    usable = width - gap * (len(parts) - 1)
    for name, v, cls in parts:
        w = v / total * usable
        if w <= 0:
            continue
        tip = escape(f"{name}: KES {kes(v)}, {v / total:.0%}")
        out.append(f'<rect class="{cls}" x="{x:.1f}" y="0" width="{w:.1f}" height="{h}" rx="4" data-tip="{tip}"/>')
        if w > 48:
            out.append(f'<text class="inside" x="{x + 10:.1f}" y="18.5">{v / total:.0%}</text>')
        x += w + gap
    out.append("</svg>")
    return "".join(out)
