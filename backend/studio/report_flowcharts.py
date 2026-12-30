"""Render simple authored process chains as portable, inert SVG figures.

This accepts the small flowchart subset used in research route reports, not
executable Mermaid directives. Unsupported diagrams must be revised before save.
"""
from __future__ import annotations

import html
import math
import re
import textwrap
import unicodedata

FENCES = re.compile(r"(?m)^\s*(```|~~~)mermaid\s*\n(.*?)^\s*\1\s*$", re.S | re.I)
NODE = r'([A-Za-z][A-Za-z0-9_]*)(?:\[([^\]\n]{1,240})\])?'
EDGE = re.compile(r'^\s*' + NODE + r'\s*-->\s*' + NODE + r'\s*;?\s*$')
DECLARATION = re.compile(r'^\s*' + NODE + r'\s*;?\s*$')


def _chain(source):
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    if not lines or not re.fullmatch(r'(?:flowchart|graph)\s+(?:LR|RL|TD|TB|BT)\s*;?', lines.pop(0)):
        raise ValueError("Use a simple Mermaid flowchart with named [step labels] and --> edges.")
    labels, edges = {}, []

    def node(ident, label):
        if label is not None:
            label = label.strip().strip('"')
            if not label or (ident in labels and labels[ident] != label):
                raise ValueError("Each process step must have one consistent, nonempty label.")
            labels[ident] = label

    for line in lines:
        edge = EDGE.fullmatch(line)
        if edge:
            left, first, right, second = edge.groups()
            node(left, first); node(right, second)
            edges.append((left, right))
            continue
        declaration = DECLARATION.fullmatch(line)
        if declaration and declaration.group(2) is not None:
            node(*declaration.groups())
            continue
        raise ValueError("This report renderer supports linear process diagrams only: one A[label] --> B[label] edge per line. Remove styles, links, directives and branches, or use a saved figure.")
    if not 2 <= len(labels) <= 16 or len(edges) != len(labels) - 1:
        raise ValueError("A process diagram must contain one connected chain of 2–16 labelled steps.")
    following, incoming = {}, set()
    for left, right in edges:
        if left not in labels or right not in labels or left in following or right in incoming:
            raise ValueError("Process diagrams need labelled steps without branches or multiple incoming edges.")
        following[left] = right; incoming.add(right)
    starts = set(labels) - incoming
    if len(starts) != 1:
        raise ValueError("A process diagram cannot contain a cycle.")
    ordered = []; current = starts.pop()
    while current is not None and current not in ordered:
        ordered.append(current); current = following.get(current)
    if current is not None or len(ordered) != len(labels):
        raise ValueError("Every process step must belong to the same chain.")
    return [labels[ident] for ident in ordered]


def render_flowchart(source, *, chinese=False):
    labels = _chain(source)
    # A two-column winding layout keeps long labels legible in the side panel.
    rows = math.ceil(len(labels) / 2); height = 100 + rows * 148
    title = "拟议流程 · 尚未经过实验验证" if chinese else "Proposed process · not experimentally validated"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" role="img" aria-label="{html.escape(title, quote=True)}">',
           f'<rect width="960" height="{height}" rx="20" fill="#faf9fd"/>',
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10Z" fill="#80648f"/></marker></defs>',
           f'<text x="36" y="43" font-family="Arial,sans-serif" font-size="22" fill="#302639">{html.escape(title)}</text>']
    positions = []
    for i, label in enumerate(labels):
        row, col = divmod(i, 2)
        if row % 2:
            col = 1 - col
        x, y = 36 + col * 464, 76 + row * 148
        positions.append((x, y))
        out += [f'<rect x="{x}" y="{y}" width="424" height="112" rx="12" fill="#eee9f5"/>',
                f'<text x="{x+18}" y="{y+23}" font-family="Arial,sans-serif" font-size="12" fill="#73578a">{i+1:02}</text>']
        width = 24 if any(unicodedata.east_asian_width(c) in {"W", "F"} for c in label) else 42
        wrapped = textwrap.wrap(label, width=width, break_long_words=True, break_on_hyphens=False)
        if len(wrapped) > 4:
            raise ValueError("Shorten the process-step labels so they fit in four lines.")
        for j, line in enumerate(wrapped):
            out.append(f'<text x="{x+18}" y="{y+46+j*18}" font-family="Arial,sans-serif" font-size="16" fill="#302639">{html.escape(line)}</text>')
    for (x1, y1), (x2, y2) in zip(positions, positions[1:]):
        if y1 == y2:
            a, b = (x1+424, x2-6) if x2 > x1 else (x1, x2+430)
            path = f'M{a} {y1+56} H{b}'
        else:
            path = f'M{x1+212} {y1+112} V{y2-6}'
        out.append(f'<path d="{path}" stroke="#80648f" stroke-width="2" fill="none" marker-end="url(#arrow)"/>')
    return ''.join(out) + '</svg>'


def report_flowcharts(body, *, chinese=False):
    matches = list(FENCES.finditer(body))
    if len(matches) != len(re.findall(r"(?m)^\s*(?:```|~~~)mermaid\b", body, re.I)):
        raise ValueError("Close every Mermaid diagram fence before saving the report.")
    return [(m.group(0), m.group(2), render_flowchart(m.group(2), chinese=chinese))
            for m in matches]
