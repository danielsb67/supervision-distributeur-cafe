"""
Connaissances "métier" du distributeur, indépendantes de l'OPC UA.

Sert à afficher un texte clair (nom de la boisson, ingrédients) et à
reconnaître quelle boisson le PLC est en train de servir à partir de
ses sorties K, D, L, S, C -- même si la commande vient du TP700.
"""

# Table 1 du TP
BOISSONS = {
    0: "Café non sucré",
    1: "Café sucré",
    2: "Café au lait",
    3: "Café au lait sucré",
    4: "Décaféiné non sucré",
    5: "Décaféiné sucré",
    6: "Décaféiné au lait",
    7: "Décaféiné au lait sucré",
    8: "Chocolat",
    9: "Cappuccino",
}

INGREDIENTS = {
    "K": "Café",
    "D": "Décaféiné",
    "L": "Lait",
    "S": "Sucre",
    "C": "Chocolat",
}


def decoder(sel: int) -> dict:
    """sel_sup (0..9) -> entrées ta, t3, t2, t1, t0 (ce que fait le PLC, TP §6.3)."""
    if not 0 <= sel <= 9:
        return {"ta": False, "t3": False, "t2": False, "t1": False, "t0": False}
    return {
        "ta": True,
        "t3": bool(sel & 0b1000),
        "t2": bool(sel & 0b0100),
        "t1": bool(sel & 0b0010),
        "t0": bool(sel & 0b0001),
    }


def equations(ta, t3, t2, t1, t0) -> dict:
    """Les 5 équations du TP §4 (attention aux barres sur K)."""
    return {
        "K": ta and (not t2) and ((not t3) or t0),
        "D": ta and t2,
        "L": ta and (t3 or t1),
        "S": ta and (t3 or t0),
        "C": ta and t3,
    }


def sorties_attendues(sel: int) -> dict:
    """Sorties K..C que le PLC DOIT produire pour la boisson n° sel."""
    return equations(**decoder(sel))


def reconnaitre_boisson(sorties: dict):
    """
    Sorties lues sur le PLC -> numéro de boisson (0..9),
    ou None si rien n'est servi / combinaison inconnue.
    """
    lues = {k: bool(sorties.get(k)) for k in INGREDIENTS}
    for n in BOISSONS:
        if sorties_attendues(n) == lues:
            return n
    return None


def texte_clair(sorties: dict) -> str:
    """Phrase lisible pour l'IHM, ex. 'Café au lait sucré : Café + Lait + Sucre'."""
    actifs = [INGREDIENTS[k] for k in INGREDIENTS if sorties.get(k)]
    if not actifs:
        return "Aucune boisson en cours"
    n = reconnaitre_boisson(sorties)
    nom = BOISSONS[n] if n is not None else "Combinaison inconnue"
    return f"{nom} : " + " + ".join(actifs)
