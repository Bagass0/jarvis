"""Découpage des sections en passages (« chunks ») de taille adaptée à la recherche.

~1 400 caractères (≈ 350 tokens) par passage, avec un léger chevauchement pour ne pas couper
une information en deux. On coupe de préférence entre deux paragraphes ou deux lignes.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.services.extraction import Section

TARGET_CHARS = 1400
MAX_CHARS = 2000
OVERLAP_CHARS = 200


@dataclass
class Chunk:
    location: str
    content: str


def _split_long(text: str) -> list[str]:
    """Paragraphe trop long : coupe par phrases, puis à la dure en dernier recours."""
    sentences = re.split(r"(?<=[.!?;:])\s+", text)
    parts, current = [], ""
    for sentence in sentences:
        while len(sentence) > TARGET_CHARS:  # pas de ponctuation : coupe à un espace
            cut = sentence.rfind(" ", 0, TARGET_CHARS)
            cut = cut if cut > TARGET_CHARS // 2 else TARGET_CHARS
            parts.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if len(current) + len(sentence) + 1 > TARGET_CHARS and current:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def chunk_section(section: Section) -> list[Chunk]:
    units: list[str] = []
    for block in re.split(r"\n\s*\n|\n", section.text):
        block = block.strip()
        if not block:
            continue
        # Blocs ramenés à la taille cible : chevauchement compris, un passage reste sous MAX_CHARS
        units += _split_long(block) if len(block) > TARGET_CHARS else [block]

    chunks: list[Chunk] = []
    current: list[str] = []
    size = 0
    for unit in units:
        if current and size + len(unit) + 1 > TARGET_CHARS:
            chunks.append(Chunk(section.location, "\n".join(current)))
            # Chevauchement : on reprend la fin du passage précédent
            tail: list[str] = []
            tail_size = 0
            for previous in reversed(current):
                if tail_size + len(previous) > OVERLAP_CHARS:
                    if not tail:  # dernier paragraphe trop long : on en reprend la fin seulement
                        cut = previous[-OVERLAP_CHARS:]
                        cut = cut[cut.find(" ") + 1 :] if " " in cut else cut
                        tail, tail_size = [cut], len(cut) + 1
                    break
                tail.insert(0, previous)
                tail_size += len(previous) + 1
            current, size = tail, tail_size
        current.append(unit)
        size += len(unit) + 1
    if current:
        chunks.append(Chunk(section.location, "\n".join(current)))
    return chunks


def chunk_sections(sections: list[Section]) -> list[Chunk]:
    return [chunk for section in sections for chunk in chunk_section(section)]


def chunk_context(path: str, location: str) -> str:
    """Contexte d'un passage : « Dossier : 2025 › Salon X › Devis · Fichier : traiteur.pdf · page 3 ».

    Le chemin est une information précieuse (année, événement, catégorie) : il est pris en compte
    par la recherche et montré au modèle.
    """
    parts = PurePosixPath(path).parts
    folders = " › ".join(parts[:-1])
    context = f"Fichier : {parts[-1] if parts else path}"
    if folders:
        context = f"Dossier : {folders} · {context}"
    if location:
        context += f" · {location}"
    return context
