"""HTML for the writer's diagrams (timeline, flow, mind map) and illustrations.

Diagrams are plain HTML + CSS (classes styled in render.BASE_CSS), so their text
is typed, never painted: spelling is exact, they follow the theme colours, wrap
on a phone and cost nothing.
"""

from __future__ import annotations

import html


def _node(node, inline, label_cls, detail_cls) -> str:
    """A node's label and detail as HTML spans (empty parts left out)."""
    label = f'<span class="{label_cls}">{inline(node["label"])}</span>' if node["label"] else ""
    detail = f'<span class="{detail_cls}">{inline(node["detail"])}</span>' if node["detail"] else ""
    return label + detail


def render_diagram(block: dict, inline) -> str:
    """A timeline, flow or mind map from the writer's nodes."""
    kind, nodes = block["kind"], block["nodes"]
    title = inline(block["title"]) if block["title"] else ""
    head = f'<p class="diagram-title">{title}</p>' if title else ""
    if kind == "timeline":
        body = '<ol class="tl">' + "".join(
            f"<li>{_node(n, inline, 'tl-when', 'tl-what')}</li>" for n in nodes) + "</ol>"
    elif kind == "flow":
        body = '<ol class="flow">' + "".join(
            f"<li>{_node(n, inline, 'flow-step', 'flow-text')}</li>" for n in nodes) + "</ol>"
    else:                                           # mindmap
        branches = []
        for n in nodes:
            kids = "".join(f"<li>{inline(c)}</li>" for c in n["children"] if c.strip())
            branches.append(
                '<div class="mm-branch">'
                + (f'<p class="mm-label">{inline(n["label"])}</p>' if n["label"] else "")
                + (f'<p class="mm-detail">{inline(n["detail"])}</p>' if n["detail"] else "")
                + (f"<ul>{kids}</ul>" if kids else "") + "</div>")
        center = f'<div class="mm-center">{title}</div>' if title else ""
        head = ""                                  # the title is the centre
        body = center + '<div class="mm-branches">' + "".join(branches) + "</div>"
    return f'<figure class="diagram diagram-{html.escape(kind)}">{head}{body}</figure>'


def render_illustration(block: dict, inline) -> str:
    """A picture made by the image model, with its caption."""
    if not block.get("src"):
        return ""
    alt = html.escape(block["title"] or "Illustration")
    cap = inline(block["title"]) if block["title"] else ""
    return (f'<figure class="fig ai-fig"><img src="{html.escape(block["src"])}" alt="{alt}" '
            f'loading="lazy"><figcaption>{cap}</figcaption></figure>')
