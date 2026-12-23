"""Versioned price estimates by state. They guide the user and are never shown as quotes."""

import json
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

TABLE = json.loads(Path(__file__).with_name("price_estimates.json").read_text(encoding="utf-8"),
                   parse_float=Decimal, parse_int=Decimal)
BASKETS = TABLE["capital_basket_reais"]
STATES = frozenset(BASKETS)
NATIONAL = sum(BASKETS.values()) / len(BASKETS)
MARGIN = TABLE["margin_percent"] / 100


def state_factor(uf):
    """Prices are anchored in São Paulo and scaled by the capital's basket."""
    return (BASKETS[uf] if uf in BASKETS else NATIONAL) / BASKETS["SP"]


def up(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def estimate_recipe(recipe, uf=None):
    factor = state_factor(uf)
    items, total = [], Decimal(0)
    for ingredient in recipe["ingredients"]:
        reference = TABLE["items"][ingredient["name"]]
        scale = Decimal(1) if ingredient["unit"] == "un" else Decimal(1000)
        value = reference["reais_per_unit"] * 100 * factor * ingredient["quantity"] / scale
        total += value
        items.append({**ingredient, "consumed_cents": up(value), "basis": reference["basis"], "sources": []})
    return {
        "status": "estimated", "recipe_id": recipe["id"], "name": recipe["name"], "portions": recipe["portions"],
        "minutes": recipe["minutes"], "ingredients": items, "steps": recipe["steps"],
        "allergens": ", ".join(recipe["allergens"]) or "Nenhum alérgeno conhecido na lista; confira os rótulos.",
        "consumed_cents": up(total), "portion_cents": up(total / recipe["portions"]),
        "low_cents": up(total * (1 - MARGIN)), "high_cents": up(total * (1 + MARGIN)),
        "uf": uf, "reference": TABLE["reference"], "note": TABLE["notice"],
    }
