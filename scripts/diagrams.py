"""Generate the README diagrams in docs/diagrams/ (light and dark aware).

The same SVG bodies are inlined in the explainer page, which styles the
classes itself. Run: python scripts/diagrams.py
"""
from pathlib import Path

STYLE = """<style>
.bg{fill:#ffffff}.box{fill:#f6f8fa;stroke:#8c959f}.frame{fill:#ddf4f7;stroke:#1b9aaa}
.proj{fill:none;stroke:#8c959f;stroke-dasharray:6 5}.you{fill:#fff1e5;stroke:#e8873a}
text{font:12px -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;fill:#1f2328}
.b{font-weight:600}.m{fill:#59636e}.code{font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:600}
.acc{fill:#0e7c8a}.yt{fill:#b45309;font-weight:600}.ln{stroke:#59636e;fill:none}.ah{fill:#59636e}
@media (prefers-color-scheme:dark){.bg{fill:#0d1117}.box{fill:#161b22;stroke:#57606a}
.frame{fill:#10292e;stroke:#3fb6c6}.proj{stroke:#57606a}.you{fill:#33220f;stroke:#e8873a}
text{fill:#e6edf3}.m{fill:#9198a1}.acc{fill:#56c7d6}.yt{fill:#f0a35e}.ln{stroke:#9198a1}.ah{fill:#9198a1}}
</style>"""

DEFS = '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path class="ah" d="M0 0L10 5L0 10z"/></marker></defs>'


def rect(x, y, w, h, cls="box", r=8):
    return f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/>'


def text(x, y, s, cls="", anchor="start"):
    c = f' class="{cls}"' if cls else ""
    a = f' text-anchor="{anchor}"' if anchor != "start" else ""
    return f'<text x="{x}" y="{y}"{c}{a}>{s}</text>'


def arrow(points, label=None, lx=None, ly=None, anchor="middle"):
    pts = " ".join(f"{x},{y}" for x, y in points)
    out = f'<polyline class="ln" points="{pts}" marker-end="url(#a)"/>'
    if label:
        out += text(lx, ly, label, "m", anchor)
    return out


def how_it_works():
    W, H = 1060, 470
    p = []
    # what you hand over
    p.append(text(20, 92, "You hand over", "yt"))
    for i, s in enumerate(["a feature or issue", "plain text", "a research topic", "something to learn"]):
        y = 104 + i * 42
        p += [rect(20, y, 150, 30, "you", 6), text(32, y + 20, s)]
    p.append(arrow([(172, 182), (210, 182)], "work", 190, 174))
    # the machine
    p += [rect(212, 58, 650, 242, "frame", 10),
          text(228, 82, "On your machine", "b acc"),
          text(338, 82, "installed once, the same for every project", "m")]
    skills = [
        ("loop-setup", ["Once a project.", "Profile, gates,", "proved to run."]),
        ("loop-design", ["Requirements,", "ADRs, criteria.", "You decide."]),
        ("loop-run", ["Build, check,", "review, repeat.", "Opens the PR."]),
        ("loop-research", ["Sourced answer,", "claims checked,", "your format."]),
        ("loop-learn", ["Coaching from", "your attempts,", "notes kept."]),
    ]
    for i, (name, lines) in enumerate(skills):
        x = 226 + i * 126
        p += [rect(x, 96, 118, 104), text(x + 10, 118, name, "code")]
        p += [text(x + 10, 140 + j * 17, s, "m") for j, s in enumerate(lines)]
    p += [rect(226, 214, 622, 72),
          text(238, 236, "loop-orchestrator + loopctl.py", "code"),
          text(238, 256, "The shared cycle all five follow: start, author, gate, evaluate, decide,", "m"),
          text(238, 273, "deliver. Keeps rounds, locks and evidence, and routes the reviewer.", "m")]
    # outputs
    outs = [("Pull request", "ready, or draft if open"), ("Brief or report", "with review notes"),
            ("Session notes", "progress, next steps")]
    for i, (t, s) in enumerate(outs):
        y = 96 + i * 62
        p += [rect(892, y, 156, 50), text(904, y + 21, t, "b"), text(904, y + 38, s, "m")]
        p.append(arrow([(864, y + 25), (890, y + 25)]))
    p.append(text(892, 86, "delivers", "m"))
    p.append(arrow([(970, 270), (970, 312)]))
    p += [rect(892, 314, 156, 46, "you", 8), text(904, 333, "You review,", "yt"), text(904, 350, "merge or act on it", "yt")]
    # project folder
    p += [rect(212, 342, 650, 118, "proj", 10),
          text(228, 364, "In each project", "b"),
          text(330, 364, "a small .loop/ folder, hidden from git unless you share it", "m")]
    files = [("profile.json", ["Gates, rules, base branch,", "reviewer routing."]),
             ("features/NAME/", ["brief.md + criteria.json:", "where design hands to build."]),
             ("runs/", ["Evidence, reports, review", "log. Stays on your machine."])]
    for i, (name, lines) in enumerate(files):
        x = 226 + i * 211
        p += [rect(x, 376, 200, 72), text(x + 10, 396, name, "code")]
        p += [text(x + 10, 414 + j * 16, s, "m") for j, s in enumerate(lines)]
    p.append(arrow([(440, 288), (440, 340)], "writes, gates", 448, 318, "start"))
    p.append(arrow([(640, 340), (640, 290)], "reads", 648, 318, "start"))
    return W, H, "".join(p), ("How agent-loop works: you hand over work, five skills on your machine run it through a "
                              "shared checking cycle, each project keeps a small .loop folder, and you get a pull "
                              "request, report or notes to review.")


def one_round():
    W, H = 1000, 190
    p = []
    boxes = [(20, 150, "Author", "writes the candidate"), (230, 150, "Gate", "format, build, tests"),
             (440, 170, "Acceptance check", "runs it for real"), (640, 170, "Review", "other harness, fresh"),
             (860, 130, "Deliver", "ready PR or brief")]
    for x, w, t, s in boxes:
        p += [rect(x, 30, w, 56), text(x + 12, 53, t, "b"), text(x + 12, 72, s, "m")]
    p.append(arrow([(172, 58), (228, 58)], "commit", 200, 50))
    p.append(arrow([(382, 58), (438, 58)], "passes", 410, 50))
    p.append(text(625, 63, "+", "b", "middle"))
    p.append(arrow([(812, 58), (858, 58)], "pass", 835, 50))
    p += [f'<polyline class="ln" points="305,88 305,124"/>', f'<polyline class="ln" points="525,88 525,124"/>',
          f'<polyline class="ln" points="725,88 725,124 95,124"/>']
    p.append(arrow([(95, 124), (95, 90)]))
    p.append(text(410, 148, "red gate, failed criteria and findings go back together: the next round", "m", "middle"))
    p.append(text(410, 168, "rounds run out: deliver what is there, with what is still open", "m", "middle"))
    return W, H, "".join(p), ("One round: the author commits a candidate, the gate runs, then an acceptance check "
                              "and a review on the other harness; failures go back to the author for the next round.")


def svg(W, H, body, label, standalone):
    head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">'
    if standalone:
        return head + STYLE + DEFS + f'<rect class="bg" width="{W}" height="{H}"/>' + body + "</svg>\n"
    return head + DEFS + body + "</svg>"


DIAGRAMS = {"how-it-works": how_it_works, "one-round": one_round}

if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "docs" / "diagrams"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in DIAGRAMS.items():
        (out / f"{name}.svg").write_text(svg(*fn(), standalone=True), encoding="utf-8")
        print(out / f"{name}.svg")
