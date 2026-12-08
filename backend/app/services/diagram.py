"""Schémas dessinés dans les fichiers fabriqués : blocs ```dot (Graphviz) ou ```mermaid (organigrammes).

Le modèle décrit le schéma en quelques lignes (bien moins de tokens qu'un dessin en caractères
┌─┐) ; Graphviz (`dot`, installé dans l'image Docker) le dessine : SVG dans le PDF, PNG dans Word
et PowerPoint, aux couleurs du document. Les organigrammes Mermaid (`graph TD`, `flowchart LR`),
que les modèles écrivent volontiers, sont convertis en Graphviz.

Sécurité : le schéma vient du modèle. Les attributs Graphviz qui lisent des fichiers du serveur
(image, shapefile, imagepath, fontpath…) sont refusés ; taille et durée de calcul sont limitées.
Un schéma illisible reste affiché comme un bloc de code.
"""

import re
import subprocess

DOT_LANGS = {"dot", "graphviz", "gv"}
MERMAID_LANGS = {"mermaid"}
MAX_SOURCE = 20_000
TIMEOUT = 15  # secondes
FORBIDDEN = re.compile(r"\b(image|imagepath|imagescale|shapefile|fontpath|fontnames)\s*=", re.IGNORECASE)


def language(info: str) -> str | None:
    """Langage d'un bloc de code s'il s'agit d'un schéma (« dot » ou « mermaid »), sinon None."""
    lang = (info or "").strip().split(" ")[0].lower()
    if lang in DOT_LANGS:
        return "dot"
    if lang in MERMAID_LANGS:
        return "mermaid"
    return None


# ---------------------------------------------------------------- Mermaid -> Graphviz

DIRECTIONS = {"TD": "TB", "TB": "TB", "BT": "BT", "LR": "LR", "RL": "RL"}
# Formes Mermaid (ouverture, fermeture) -> forme Graphviz ; les plus longues d'abord
SHAPES = [
    ("((", "))", "circle"), ("([", "])", "box"), ("[(", ")]", "cylinder"), ("[[", "]]", "box"),
    ("{{", "}}", "hexagon"), ("[/", "/]", "parallelogram"), ("[", "]", "box"), ("(", ")", "box"),
    ("{", "}", "diamond"), (">", "]", "cds"),
]
NODE_ID = re.compile(r"\s*([\w\-]+)")
EDGE = re.compile(
    r"\s*(?:"
    r"(?P<text1>--|==|-\.)\s*(?P<label1>[^-=.>|][^>]*?)\s*(?:-->|==>|\.->)"  # -- texte -->
    r"|(?P<arrow><-->|-\.->|-->|==>|---|--o|--x|-\.-)"  # flèche simple
    r")\s*(?:\|(?P<label2>[^|]*)\|)?\s*"
)


def _clean(label: str) -> str:
    label = label.strip().strip('"').strip()
    label = re.sub(r"<br\s*/?>", "\n", label, flags=re.IGNORECASE)
    return label.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _node(text: str, pos: int, nodes: dict[str, tuple[str, str]], cluster: list[str] | None) -> int | None:
    match = NODE_ID.match(text, pos)
    if not match:
        return None
    node_id, pos = match.group(1), match.end()
    for opening, closing, shape in SHAPES:
        if text.startswith(opening, pos):
            end = text.find(closing, pos + len(opening))
            if end < 0:
                return None
            nodes[node_id] = (_clean(text[pos + len(opening):end]), shape)
            pos = end + len(closing)
            break
    else:
        nodes.setdefault(node_id, (_clean(node_id), "box"))
    if cluster is not None and node_id not in cluster:
        cluster.append(node_id)
    return pos


def mermaid_to_dot(source: str) -> str | None:
    """Organigramme Mermaid -> Graphviz ; None si ce n'en est pas un (séquence, Gantt…)."""
    lines = [l.strip() for l in re.split(r"[\n;]", source) if l.strip() and not l.strip().startswith("%%")]
    if not lines:
        return None
    header = lines[0].split()
    if header[0].lower() not in ("graph", "flowchart"):
        return None
    rankdir = DIRECTIONS.get(header[1].upper() if len(header) > 1 else "TB", "TB")
    nodes: dict[str, tuple[str, str]] = {}
    edges: list[str] = []
    clusters: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for line in lines[1:]:
        word = line.split()[0].lower()
        if word in ("classdef", "class", "style", "linkstyle", "click", "direction"):
            continue
        if word == "subgraph":
            title = line[len("subgraph"):].strip()
            bracket = re.search(r"\[(.*)\]", title)
            current = []
            clusters.append((_clean(bracket.group(1) if bracket else title), current))
            continue
        if word == "end":
            current = None
            continue
        pos = _node(line, 0, nodes, current)
        if pos is None:
            continue
        previous = NODE_ID.match(line).group(1)
        while pos < len(line):
            edge = EDGE.match(line, pos)
            if not edge:
                break
            after = _node(line, edge.end(), nodes, current)
            if after is None:
                break
            target = NODE_ID.match(line, edge.end()).group(1)
            arrow = edge.group("arrow") or edge.group("text1")
            attrs = []
            label = edge.group("label1") or edge.group("label2")
            if label:
                attrs.append(f'label="{_clean(label)}"')
            if arrow in ("---", "-.-"):
                attrs.append("arrowhead=none")
            if arrow and arrow.startswith("-."):
                attrs.append("style=dashed")
            if arrow and arrow.startswith("=="):
                attrs.append("penwidth=2")
            if arrow == "<-->":
                attrs.append("dir=both")
            edges.append(f'"{previous}" -> "{target}"' + (f" [{', '.join(attrs)}]" if attrs else ""))
            previous, pos = target, after
    if not nodes:
        return None
    out = [f"digraph G {{\n  rankdir={rankdir};"]
    out += [f'  "{n}" [label="{label}", shape={shape}];' for n, (label, shape) in nodes.items()]
    for k, (title, members) in enumerate(clusters):
        inside = " ".join(f'"{m}";' for m in members)
        out.append(f'  subgraph cluster_{k} {{ label="{title}"; style="rounded,dashed"; color="#9CA3AF"; {inside} }}')
    out += [f"  {e};" for e in edges]
    out.append("}")
    return "\n".join(out)


# ---------------------------------------------------------------- rendu


def _tint(color: str, amount: float = 0.88) -> str:
    """Couleur éclaircie (fond des cases)."""
    r, g, b = (int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return "#{:02X}{:02X}{:02X}".format(*(round(c + (255 - c) * amount) for c in (r, g, b)))


def render(source: str, lang: str, fmt: str, *, accent: str, font: str | None = None) -> bytes | None:
    """Dessine le schéma (fmt « svg » ou « png ») ; None s'il est illisible ou refusé."""
    if len(source) > MAX_SOURCE:
        return None
    if lang == "mermaid":
        converted = mermaid_to_dot(source)
        if converted is None:
            return None
        source = converted
    elif FORBIDDEN.search(source):
        return None
    family = font or "Liberation Sans"
    options = [
        # Style par défaut (le schéma peut le préciser lui-même)
        f"-Gfontname={family}", f"-Nfontname={family}", f"-Efontname={family}",
        "-Gfontsize=12", "-Nfontsize=11", "-Efontsize=10", "-Gnodesep=0.35", "-Granksep=0.45", "-Gpad=0.15",
        "-Nshape=box", "-Nstyle=rounded,filled", f"-Nfillcolor={_tint(accent)}", f"-Ncolor={accent}",
        "-Nfontcolor=#111827", "-Nmargin=0.18,0.08", "-Ecolor=#6B7280", "-Efontcolor=#374151",
        "-Gbgcolor=white" if fmt == "png" else "-Gbgcolor=transparent",
    ]
    if fmt == "png":
        options.append("-Gdpi=200")
    try:
        result = subprocess.run(
            ["dot", f"-T{fmt}", *options], input=source.encode(), capture_output=True, timeout=TIMEOUT, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    if fmt == "svg":  # pour l'insérer dans la page : sans en-tête XML ni DOCTYPE
        svg = result.stdout.decode("utf-8", "replace")
        start = svg.find("<svg")
        return svg[start:].encode() if start >= 0 else None
    return result.stdout
