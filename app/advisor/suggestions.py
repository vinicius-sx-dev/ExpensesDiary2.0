"""Automatic suggestions from detected habits. Deterministic: no AI and no invented quotes."""

import re
from datetime import date

from app.advisor.catalog import CATALOG
from app.advisor.engine import completion_date
from app.advisor.estimates import estimate_recipe
from app.merchant_text import fold

MEAT = re.compile(r"\b(carne|frango|sardinha|peixe|presunto|bacon)\b")
ANIMAL = re.compile(r"\b(ovos?|leite(?! de coco)|queijo|iogurte|ricota|manteiga|mel)\b")
RESTRICTIONS = {
    "gluten": {"trigo", "aveia"}, "lactose": {"leite"}, "ovo": {"ovo"}, "amendoim": {"amendoim"},
    "peixe": {"peixe"}, "vegetariano": set(), "vegano": {"ovo", "leite"},
}
WEEKDAYS = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")

# cost_percent is an explicit planning assumption over the user's own average.
ALTERNATIVES = {
    "games": [
        {"id": "library", "title": "Jogar algo que você já tem", "cost_percent": 0, "hobbies": {"jogos"},
         "steps": "Escolha um jogo parado na sua biblioteca. Combine consigo terminar um antes de comprar o próximo."},
        {"id": "free-games", "title": "Testar um jogo gratuito", "cost_percent": 0, "hobbies": {"jogos"},
         "steps": "Filtre por gratuitos na loja que você usa. Defina antes que não vai comprar itens dentro do jogo."},
        {"id": "board", "title": "Noite de jogos de mesa ou cartas", "cost_percent": 10, "hobbies": {"amigos", "familia"},
         "steps": "Chame alguém, use um baralho ou um jogo emprestado e divida um lanche simples."},
        {"id": "walk", "title": "Caminhada, corrida ou bola no parque", "cost_percent": 0, "hobbies": {"esportes", "natureza"},
         "steps": "Separe a roupa cedo, escolha um lugar movimentado e bem iluminado e comece com 30 minutos."},
        {"id": "library-books", "title": "Livro da biblioteca pública", "cost_percent": 0, "hobbies": {"leitura"},
         "steps": "Consulte a biblioteca da sua cidade, faça o cadastro e pegue um livro emprestado."},
    ],
    "events": [
        {"id": "home-party", "title": "Encontro em casa com custo dividido", "cost_percent": 40, "hobbies": {"amigos", "musica"},
         "steps": "Combine o valor por pessoa, cada um leva um item e façam a lista de músicas juntos."},
        {"id": "public-event", "title": "Evento gratuito da sua cidade", "cost_percent": 20, "hobbies": {"musica", "arte", "cinema"},
         "steps": "Veja a agenda da prefeitura, do Sesc e de centros culturais. Reserve só o transporte e a comida."},
        {"id": "half-price", "title": "Meia-entrada ou lote antecipado", "cost_percent": 50, "hobbies": {"cinema", "musica"},
         "steps": "Confira se você tem direito à meia-entrada e compare os lotes no site oficial antes do dia."},
    ],
    "subscriptions": [
        {"id": "rotate", "title": "Alternar assinaturas: uma por mês", "cost_percent": 0, "hobbies": set(),
         "steps": "Pause a que você menos usou. Antes, confira multa, fidelidade e a data da próxima cobrança."},
    ],
    "beauty": [
        {"id": "spacing", "title": "Espaçar um pouco o próximo atendimento", "cost_percent": 50, "hobbies": set(),
         "steps": "Adie o próximo horário em uma ou duas semanas, se fizer sentido para você, e avise com antecedência."},
    ],
    "impulse": [
        {"id": "wait", "title": "Esperar 48 horas antes de comprar", "cost_percent": 0, "hobbies": set(),
         "steps": "Salve o produto em uma lista. Se ainda quiser depois de dois dias, compare o preço em três lojas."},
    ],
}


def suitable(recipe, restrictions):
    text = " ".join(fold(i["name"]) for i in recipe["ingredients"])
    if {"vegetariano", "vegano"} & set(restrictions) and MEAT.search(text):
        return False
    if "vegano" in restrictions and ANIMAL.search(text):
        return False
    blocked = set().union(*(RESTRICTIONS[r] for r in restrictions)) if restrictions else set()
    return not blocked & set(recipe["allergens"])


def recipe_kinds(pattern):
    text = fold(" ".join(pattern.get("merchants", [])))
    if re.search(r"burg|hamburg|mc ?donald|lanch|dog", text):
        return ["burger", "sandwich"]
    if re.search(r"padaria|cafe|panific|confeit|sorvet|acai", text) or (pattern.get("hour") or 12) < 11:
        return ["breakfast", "snack"]
    if (pattern.get("hour") or 20) < 15:
        return ["lunchbox", "quick"]
    return ["burger", "sandwich", "baked", "quick"]


def choose(items, week):
    """Rotate weekly so the same idea is not repeated forever."""
    return items[week % len(items)]


def alternative_for(pattern, profile, week):
    restrictions = profile.get("restrictions", [])
    if pattern["strategy"] == "fast_food":
        kinds = recipe_kinds(pattern)
        for group in ([kinds[0]], kinds, None):
            recipes = [r for r in CATALOG.values() if (group is None and r["kind"] != "drink" or r["kind"] in (group or []))
                       and suitable(r, restrictions)]
            if recipes:
                return estimate_recipe(choose(recipes, week), profile.get("uf"))
        return None
    options = ALTERNATIVES.get(pattern["strategy"])
    if not options:
        return None
    hobbies = set(profile.get("hobbies", []))
    liked = [o for o in options if o["hobbies"] & hobbies] or options
    option = choose(liked, week)
    cost = -(-pattern["average_cents"] * option["cost_percent"] // 100)
    return {"status": "estimated", "id": option["id"], "name": option["title"], "steps": option["steps"],
            "consumed_cents": cost, "note": "Custo da alternativa estimado a partir do seu próprio gasto médio."}


def reais(cents):
    whole, part = divmod(cents, 100)
    return f"R$ {whole:,}".replace(",", ".") + f",{part:02d}"


TITLES = {"fast_food": "lanche ou comida fora", "games": "jogos", "events": "festas e eventos",
          "subscriptions": "assinaturas", "beauty": "beleza", "impulse": "compras não planejadas"}


def build(patterns, profile, as_of: date, goal=None, goal_state=None):
    """Compare the average purchase with the whole recipe, the conservative reading."""
    result = []
    week = as_of.isocalendar().week
    for pattern in patterns:
        if pattern["strategy"] in profile.get("muted", []) or pattern["strategy"] not in TITLES:
            continue
        alternative = alternative_for(pattern, profile, week)
        if alternative is None:
            continue
        saving = pattern["average_cents"] - alternative["consumed_cents"]
        if saving < 100:
            continue
        per_month = pattern["occurrences"] * 30 / pattern["window_days"]
        times = max(1, int(per_month / 2 + 0.5))
        monthly = saving * times
        name = TITLES[pattern["strategy"]]
        when = f"{'Todo' if pattern['weekday'] in (5, 6) else 'Toda'} {WEEKDAYS[pattern['weekday']]}" if pattern["weekday"] is not None else ""
        impact = None
        if goal is not None and goal_state and goal_state["baseline_date"] and goal_state["remaining_cents"]:
            better = completion_date(goal_state["remaining_cents"], goal_state["actual_monthly_cents"] + monthly,
                                     as_of, goal.contribution_day)
            impact = max(0, (date.fromisoformat(goal_state["baseline_date"]) - better).days) if better else None
        result.append({
            "strategy": pattern["strategy"], "label": name, "weekday": pattern["weekday"], "hour": pattern["hour"],
            "confirmed": pattern["confirmed"], "average_cents": pattern["average_cents"],
            "occurrences": pattern["occurrences"], "alternative": alternative,
            "saving_cents": saving, "times_per_month": times, "monthly_saving_cents": monthly, "days_earlier": impact,
            "title": f"{when} costuma ter {name}" if when else f"Você costuma gastar com {name}",
            "body": f"Você gasta em média {reais(pattern['average_cents'])}. {alternative['name']}: cerca de "
                    f"{reais(alternative['consumed_cents'])}. Economia estimada: {reais(saving)}.",
            "discreet_body": "Há uma alternativa para sua rotina de hoje. Abra o app para ver.",
        })
    return sorted(result, key=lambda item: item["monthly_saving_cents"], reverse=True)
