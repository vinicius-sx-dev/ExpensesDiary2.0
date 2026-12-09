"""Versioned original recipe collection. Monetary estimates require price evidence."""
import re
from pathlib import Path


def load_catalog():
    source = Path(__file__).with_name("recipe_catalog.txt").read_text(encoding="utf-8")
    items = {}
    for line in source.splitlines():
        if not line or line.startswith("#"):
            continue
        slug, name, kind, portions, minutes, allergens, ingredients, steps = line.split("|")
        if slug in items or not re.fullmatch(r"[a-z0-9-]+", slug) or not steps:
            raise ValueError("Invalid recipe catalog record")
        parsed = []
        for ingredient in ingredients.split(";"):
            value, unit, label = ingredient.split(" ", 2)
            if int(value) <= 0 or unit not in {"g", "ml", "un"} or not label:
                raise ValueError("Invalid recipe quantity")
            parsed.append({"quantity": int(value), "unit": unit, "name": label})
        if int(portions) < 1 or int(minutes) < 1 or not parsed:
            raise ValueError("Incomplete recipe")
        items[slug] = {
            "id": slug, "name": name, "kind": kind, "portions": int(portions),
            "minutes": int(minutes), "allergens": allergens.split(", ") if allergens else [],
            "ingredients": parsed, "steps": steps, "portion_cents": None,
        }
    return items


CATALOG = load_catalog()
