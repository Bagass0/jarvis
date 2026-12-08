"""Outil `create_file` : le modèle fabrique un fichier Word, PDF, Excel ou PowerPoint à la demande.

Le modèle écrit le contenu en Markdown et remplit une fiche de style (police, couleurs,
orientation…) d'après ce que l'utilisateur a demandé ; le reste suit le style maison.
Le fichier n'est pas stocké : la réponse garde sa description (format, titre, contenu, style)
et il est mis en page au moment du téléchargement, comme l'export d'une réponse.
"""

import re
from types import NoneType, UnionType
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel, Field, ValidationError

from app.services.export import ExportFormat, FileStyle

MAX_FILES = 3  # fichiers au plus par réponse
NAME = "create_file"

JSON_TYPES = {str: "string", float: "number", int: "integer", bool: "boolean"}
ALIASES = {"word": "docx", "doc": "docx", "excel": "xlsx", "xls": "xlsx", "powerpoint": "pptx", "ppt": "pptx"}


def _style_schema() -> dict[str, Any]:
    """Schéma simple de la fiche de style (sans anyOf/null, mieux suivi par les petits modèles)."""
    properties = {}
    for name, info in FileStyle.model_fields.items():
        annotation = info.annotation
        if get_origin(annotation) in (Union, UnionType):
            annotation = next(a for a in get_args(annotation) if a is not NoneType)
        properties[name] = {"type": JSON_TYPES[annotation], "description": info.description}
    return {
        "type": "object",
        "description": "Caractéristiques demandées par l'utilisateur, et seulement celles-là (le reste suit le style maison).",
        "properties": properties,
    }


FILE_TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Fabrique un fichier à télécharger : docx (Word, modifiable), pdf (prêt à envoyer), "
            "xlsx (Excel : chaque tableau Markdown devient une feuille, les montants deviennent des nombres "
            "et une ligne « Total » devient une formule) ou pptx (PowerPoint : chaque titre ## ouvre une "
            "diapositive, avec des puces courtes). Pour un schéma (étapes, flux, architecture, organigramme), "
            "écris un bloc ```dot (Graphviz : digraph { A -> B; }) dans content : il est dessiné dans le "
            "fichier ; jamais de schéma dessiné en caractères. Contenu concis : l'essentiel. Uniquement quand l'utilisateur demande explicitement un "
            "fichier (Word, PDF, Excel, PowerPoint…) ; jamais de toi-même, même pour un tableau, une liste, "
            "un e-mail ou un texte long : ceux-là s'écrivent directement dans la réponse."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "format": {"type": "string", "enum": list(get_args(ExportFormat)), "description": "Type de fichier"},
                "title": {"type": "string", "description": "Titre du document (sert aussi de nom de fichier)"},
                "content": {
                    "type": "string",
                    "description": "Contenu complet en Markdown (titres ##, listes, tableaux), sans répéter le titre",
                },
                "style": _style_schema(),
            },
            "required": ["format", "title", "content"],
        },
    },
}

INSTRUCTION = (
    "Tu sais fabriquer des fichiers Word, PDF, Excel et PowerPoint avec l'outil create_file, mais "
    "seulement quand l'utilisateur le demande explicitement ; sinon, réponds normalement dans le chat "
    "(tableaux, listes et textes compris). Quand il demande un fichier, appelle toujours create_file avec le "
    "contenu complet et, dans style, les caractéristiques qu'il a demandées (police, couleurs, orientation, "
    "page de garde, pied de page…). Ne prétends jamais avoir créé un fichier sans avoir appelé l'outil. "
    "Le fichier s'affiche tout seul sous ta réponse, avec son bouton de téléchargement : n'écris aucun lien "
    "et ne recopie pas le contenu. Après l'appel, présente brièvement chaque fichier : une phrase sur son "
    "rôle puis 2 à 4 puces sur ce qu'il contient (sections, onglets, diapositives, points à compléter), et "
    "termine si utile par une phrase sur la suite possible."
)


# Mots qui signalent une demande de fichier. Sans eux, l'outil n'est même pas proposé au modèle :
# pas de fichier fabriqué sans raison, et un prompt plus court (réponse plus rapide).
ASKED = re.compile(
    r"\b(fichiers?|word|docx?|pdf|excel|xlsx?|tableur|classeur|powerpoint|pptx?|diapo\w*|slides?|"
    r"présentation|presentation|document|télécharg\w*|telecharg\w*|export\w*)\b",
    re.IGNORECASE,
)


def asked(question: str, previous_answer_made_file: bool = False) -> bool:
    """Proposer create_file ? Si la question parle d'un fichier, ou si la réponse précédente en a fait
    un (« mets-le en rouge », « ajoute une ligne » : retouche du fichier)."""
    return previous_answer_made_file or bool(ASKED.search(question))


TRUNCATED = (
    "Fichier non créé : il a été coupé, la mémoire du modèle est pleine. Rappelle create_file avec un "
    "contenu nettement plus court (l'essentiel ; un schéma en bloc ```dot de quelques lignes)."
)


class FileSpec(BaseModel):
    """Description d'un fichier fabriqué, enregistrée avec la réponse."""

    format: ExportFormat
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=200_000)
    style: FileStyle = Field(default_factory=FileStyle)


def parse(arguments: dict[str, Any]) -> FileSpec | str:
    """Arguments de l'appel -> fichier, ou message d'erreur renvoyé au modèle pour qu'il corrige."""
    data = dict(arguments)
    if isinstance(data.get("format"), str):
        fmt = data["format"].strip().lower().lstrip(".")
        data["format"] = ALIASES.get(fmt, fmt)
    if isinstance(data.get("title"), str):  # le modèle l'écrit parfois comme un nom de fichier
        title = re.sub(r"\.(pdf|docx?|xlsx?|pptx?)\s*$", "", data["title"].strip(), flags=re.IGNORECASE)
        data["title"] = title.replace("_", " ").strip()
    if not isinstance(data.get("style"), dict):
        data.pop("style", None)
    try:
        return FileSpec.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in exc.errors())
        return f"Fichier non créé ({problems}). Corrige les paramètres et rappelle create_file."
