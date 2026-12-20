"""
Diagnostic de ta_sup : pourquoi le TP700 affiche
« Tag ta_sup : value could not be written to the PLC » ?

Le script interroge le serveur OPC UA de l'automate réel. Le TP700 n'utilise pas OPC UA
(il passe par sa connexion IHM), mais les cases « Accessible / Inscriptible depuis
IHM/OPC UA » de TIA sont communes : ce que dit le serveur OPC UA éclaire donc aussi le pupitre.

Lancement, depuis le dossier du projet, PC branché sur l'automate :
    python diag_ta_sup.py               a) inventaire  b) attributs  c) écritures  e) rebond
    python diag_ta_sup.py inventaire    a) et b) seulement (lecture seule)
    python diag_ta_sup.py ecriture      c) seulement
    python diag_ta_sup.py surveiller    d) 30 s de surveillance : appuyer sur le TP700 pendant ce temps
    python diag_ta_sup.py surveiller 60 idem avec une autre durée (en secondes)
    python diag_ta_sup.py rebond        e) seulement

Écritures faites par ce script (et seulement celles-là) : ta_sup True puis False,
sel_sup = 3, puis retour de sel_sup à sa valeur d'origine. ta_sup est remis à False à la fin,
même en cas d'erreur.
"""
import sys
import time
from datetime import datetime

from opcua import Client, ua

import config

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

MAX_PROFONDEUR = 8
MAX_NOEUDS = 4000

NOMS_RECHERCHES = ("ta_sup", "sel_sup")                       # recherche par morceau de nom
NOMS_EXACTS = ("K", "D", "L", "S", "C", "ta", "t3", "t2", "t1", "t0")  # recherche par nom exact
ORDRE_SURVEILLANCE = ["ta_sup", "sel_sup", "ta", "t3", "t2", "t1", "t0", "K", "D", "L", "S", "C"]


# ----------------------------------------------------------------------------------------
# Outils
# ----------------------------------------------------------------------------------------
def heure():
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def titre(texte):
    print("\n" + "=" * 90)
    print(texte)
    print("=" * 90)


def lire_attribut(client, noeud, attribut):
    """Retourne (valeur, nom_du_StatusCode). Ne lève pas d'exception sur un mauvais code."""
    dv = client.uaclient.get_attributes([noeud.nodeid], attribut)[0]
    valeur = dv.Value.Value if dv.Value is not None else None
    return valeur, dv.StatusCode.name


def nom_type(nodeid):
    if nodeid is None:
        return "?"
    if getattr(nodeid, "NamespaceIndex", 1) == 0:
        return ua.ObjectIdNames.get(nodeid.Identifier, str(nodeid))
    return str(nodeid)


def decoder_acces(octet):
    """AccessLevel / UserAccessLevel : bit 0 = lecture, bit 1 = écriture."""
    if octet is None:
        return "illisible"
    lecture = "lecture OUI" if octet & 1 else "lecture NON"
    ecriture = "écriture OUI" if octet & 2 else "écriture NON"
    return f"{lecture}, {ecriture} (valeur brute {octet})"


def decoder_masque(masque):
    if masque is None:
        return "illisible"
    return f"{masque} (0 = aucun attribut modifiable)" if masque == 0 else str(masque)


def ecrire(client, noeud, valeur, type_ua):
    """Écrit un DataValue sans horodatage et retourne le nom exact du StatusCode."""
    dv = ua.DataValue(ua.Variant(valeur, type_ua))
    resultats = client.uaclient.set_attributes([noeud.nodeid], [dv], ua.AttributeIds.Value)
    return resultats[0].name


# ----------------------------------------------------------------------------------------
# a) Parcours de l'espace d'adressage
# ----------------------------------------------------------------------------------------
class Variable:
    def __init__(self, noeud, nom, chemin):
        self.noeud = noeud
        self.nom = nom
        self.chemin = chemin            # liste de noms, de la racine jusqu'à la variable
        self.nodeid = noeud.nodeid.to_string()

    @property
    def chemin_txt(self):
        return " > ".join(self.chemin)

    @property
    def court(self):
        return "/".join(self.chemin[-2:])


def parcourir(client):
    """Parcourt Objects en profondeur et retourne les variables recherchées."""
    trouvees, vus, compteur = [], set(), [0]
    types_noeud = ua.NodeClass.Object | ua.NodeClass.Variable

    def marche(noeud, chemin, profondeur):
        if profondeur > MAX_PROFONDEUR or compteur[0] > MAX_NOEUDS:
            return
        try:
            enfants = noeud.get_children_descriptions(
                refs=ua.ObjectIds.HierarchicalReferences, nodeclassmask=types_noeud)
        except Exception:
            return
        for d in enfants:
            if d.NodeId.NamespaceIndex == 0:         # nœuds standards OPC UA : inutile
                continue
            cle = d.NodeId.to_string()
            if cle in vus:                           # la CPU apparaît à deux endroits
                continue
            vus.add(cle)
            compteur[0] += 1
            nom = d.BrowseName.Name
            sous = chemin + [nom]
            enfant = client.get_node(d.NodeId)
            if d.NodeClass == ua.NodeClass.Variable:
                bas = nom.lower()
                if any(m in bas for m in NOMS_RECHERCHES) or nom in NOMS_EXACTS:
                    trouvees.append(Variable(enfant, nom, sous))
            marche(enfant, sous, profondeur + 1)

    marche(client.get_objects_node(), ["Objects"], 0)
    return trouvees, compteur[0]


def inventaire(client):
    titre("a) INVENTAIRE : variables ta_sup, sel_sup (et K D L S C ta t3 t2 t1 t0)")
    variables, n = parcourir(client)
    print(f"{n} nœuds parcourus.")
    if not variables:
        print("AUCUNE variable trouvée. L'espace d'adressage est vide pour ces noms :")
        print("  -> le DB / les variables ne sont pas publiés en OPC UA (ou projet non chargé).")
        return variables
    cibles = [v for v in variables if any(m in v.nom.lower() for m in NOMS_RECHERCHES)]
    print(f"\nNœuds dont le nom contient 'ta_sup' ou 'sel_sup' : {len(cibles)}")
    for v in cibles:
        print(f"  - {v.chemin_txt}\n      NodeId : {v.nodeid}")
    ta = [v for v in variables if v.nom == "ta_sup"]
    if len(ta) > 1:
        print(f"\n>>> ATTENTION : {len(ta)} variables 'ta_sup' différentes existent !")
    elif len(ta) == 1:
        print("\nUne seule variable 'ta_sup' existe.")
    else:
        print("\n>>> Aucune variable nommée exactement 'ta_sup'.")
    autres = [v for v in variables if v not in cibles]
    print(f"\nAutres variables trouvées (K D L S C ta t3 t2 t1 t0) : {len(autres)}")
    for v in autres:
        print(f"  - {v.chemin_txt}   [{v.nodeid}]")
    return variables


# ----------------------------------------------------------------------------------------
# b) Attributs de chaque variable
# ----------------------------------------------------------------------------------------
def attributs(client, variables):
    titre("b) ATTRIBUTS : type, droits d'accès, masque d'écriture, valeur")
    for v in variables:
        n = v.noeud
        type_id, _ = lire_attribut(client, n, ua.AttributeIds.DataType)
        acces, s_acces = lire_attribut(client, n, ua.AttributeIds.AccessLevel)
        acces_u, s_acces_u = lire_attribut(client, n, ua.AttributeIds.UserAccessLevel)
        masque, _ = lire_attribut(client, n, ua.AttributeIds.WriteMask)
        masque_u, _ = lire_attribut(client, n, ua.AttributeIds.UserWriteMask)
        valeur, s_val = lire_attribut(client, n, ua.AttributeIds.Value)
        print(f"\n{v.chemin_txt}")
        print(f"   NodeId           : {v.nodeid}")
        print(f"   DataType         : {nom_type(type_id)}")
        print(f"   AccessLevel      : {decoder_acces(acces)}     [{s_acces}]")
        print(f"   UserAccessLevel  : {decoder_acces(acces_u)}     [{s_acces_u}]   <- droits de NOTRE session")
        print(f"   WriteMask        : {decoder_masque(masque)}")
        print(f"   UserWriteMask    : {decoder_masque(masque_u)}")
        print(f"   Valeur           : {valeur!r}     StatusCode : {s_val}")


# ----------------------------------------------------------------------------------------
# c) Écritures de test
# ----------------------------------------------------------------------------------------
def ecritures(client, variables):
    titre("c) ÉCRITURES DE TEST (DataValue sans horodatage)")
    ta_sup = [v for v in variables if v.nom == "ta_sup"]
    sel_sup = [v for v in variables if v.nom == "sel_sup"]
    if not ta_sup and not sel_sup:
        print("Rien à tester : ni ta_sup ni sel_sup n'ont été trouvés.")
        return
    for v in ta_sup:
        print(f"\nta_sup : {v.chemin_txt}  [{v.nodeid}]")
        try:
            r1 = ecrire(client, v.noeud, True, ua.VariantType.Boolean)
            print(f"   ecriture True  (Boolean) -> {r1}")
            time.sleep(0.5)
            valeur, _ = lire_attribut(client, v.noeud, ua.AttributeIds.Value)
            print(f"   relecture après 0,5 s    -> {valeur!r}")
        finally:
            r2 = ecrire(client, v.noeud, False, ua.VariantType.Boolean)
            print(f"   ecriture False (Boolean) -> {r2}")
    for v in sel_sup:
        print(f"\nsel_sup : {v.chemin_txt}  [{v.nodeid}]")
        origine, s_orig = lire_attribut(client, v.noeud, ua.AttributeIds.Value)
        r = ecrire(client, v.noeud, 3, ua.VariantType.Byte)
        print(f"   ecriture 3 (Byte)        -> {r}")
        valeur, _ = lire_attribut(client, v.noeud, ua.AttributeIds.Value)
        print(f"   relecture                -> {valeur!r}")
        if s_orig == "Good" and origine is not None:
            r = ecrire(client, v.noeud, int(origine), ua.VariantType.Byte)
            print(f"   remise à la valeur d'origine ({origine}) -> {r}")


# ----------------------------------------------------------------------------------------
# d) Surveillance pendant l'appui sur le TP700
# ----------------------------------------------------------------------------------------
def variables_a_surveiller(variables):
    choisies = []
    for nom in ORDRE_SURVEILLANCE:
        choisies += [v for v in variables if v.nom == nom]
    return choisies


def lire_tout(client, surveilles):
    ids = [v.nodeid for v in surveilles]
    noeuds = [v.noeud.nodeid for v in surveilles]
    dvs = client.uaclient.get_attributes(noeuds, ua.AttributeIds.Value)
    etat = {}
    for v, dv in zip(surveilles, dvs):
        if dv.StatusCode.is_good():
            etat[v.nodeid] = dv.Value.Value
        else:
            etat[v.nodeid] = f"ERR:{dv.StatusCode.name}"
    return etat


def surveiller(client, variables, duree=30.0, periode=0.1, compte_a_rebours=0):
    surveilles = variables_a_surveiller(variables)
    titre(f"d) SURVEILLANCE pendant {duree:.0f} s (lecture toutes les {periode*1000:.0f} ms)")
    if not surveilles:
        print("Aucune variable à surveiller.")
        return
    libelles = {v.nodeid: v.court for v in surveilles}
    homonymes = [v.nom for v in surveilles if sum(1 for w in surveilles if w.nom == v.nom) > 1]
    print("Variables surveillées :")
    for v in surveilles:
        print(f"   {libelles[v.nodeid]:<32} {v.nodeid}")
    if homonymes:
        print(f"(plusieurs variables portent le même nom : {sorted(set(homonymes))})")
    for i in range(compte_a_rebours, 0, -1):
        print(f"   début dans {i} s ...", flush=True)
        time.sleep(1)
    print(f"\n{heure()}  >>> APPUIE MAINTENANT SUR UN BOUTON DU TP700 <<<", flush=True)
    precedent = lire_tout(client, surveilles)
    print(f"{heure()}  état initial : " + "  ".join(f"{libelles[k]}={v}" for k, v in precedent.items()))
    fin = time.time() + duree
    nb = 0
    while time.time() < fin:
        time.sleep(periode)
        try:
            courant = lire_tout(client, surveilles)
        except Exception as e:
            # L'automate a coupé la session : on le note, on se reconnecte et on continue.
            print(f"{heure()}  !! connexion perdue ({type(e).__name__}), reconnexion ...", flush=True)
            try:
                client.disconnect()
            except Exception:
                pass
            time.sleep(0.5)
            try:
                client.connect()
                precedent = lire_tout(client, surveilles)
                print(f"{heure()}  !! reconnecté", flush=True)
            except Exception as e2:
                print(f"{heure()}  !! reconnexion impossible : {type(e2).__name__}", flush=True)
            continue
        for cle, val in courant.items():
            if val != precedent[cle]:
                nb += 1
                print(f"{heure()}  {libelles[cle]:<32} {precedent[cle]!r} -> {val!r}", flush=True)
        precedent = courant
    print(f"\nFin. {nb} changement(s) observé(s) en {duree:.0f} s.")
    if nb == 0:
        print("Aucun changement : ni ta_sup ni les autres variables n'ont bougé pendant l'appui.")


# ----------------------------------------------------------------------------------------
# e) Le programme de l'automate remet-il ta_sup à False ?
# ----------------------------------------------------------------------------------------
def rebond(client, variables):
    titre("e) REBOND : ta_sup = True reste-t-il à True pendant 3 s ?")
    ta_sup = [v for v in variables if v.nom == "ta_sup"]
    if not ta_sup:
        print("Aucun ta_sup trouvé.")
        return
    for v in ta_sup:
        print(f"\nta_sup : {v.chemin_txt}  [{v.nodeid}]")
        try:
            r = ecrire(client, v.noeud, True, ua.VariantType.Boolean)
            t0 = time.time()
            print(f"   {heure()} ecriture True -> {r}")
            if r != "Good":
                print("   écriture refusée : test impossible.")
                continue
            derniere, retombe_a = True, None
            while time.time() - t0 < 3.0:
                time.sleep(0.05)
                valeur, _ = lire_attribut(client, v.noeud, ua.AttributeIds.Value)
                if valeur != derniere:
                    print(f"   {heure()} la valeur passe à {valeur!r} après {(time.time()-t0)*1000:.0f} ms")
                    if valeur is False and retombe_a is None:
                        retombe_a = (time.time() - t0) * 1000
                    derniere = valeur
            if retombe_a is None:
                print("   -> RESTE à True pendant 3 s : aucune instruction du programme ne la remet à False.")
            else:
                print(f"   -> REMISE à False par l'automate après ~{retombe_a:.0f} ms : "
                      "une instruction du programme écrit aussi ta_sup.")
        finally:
            r2 = ecrire(client, v.noeud, False, ua.VariantType.Boolean)
            print(f"   {heure()} remise à False par le script -> {r2}")


# ----------------------------------------------------------------------------------------
def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "tout"
    duree = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    print(f"Connexion à {config.OPC_URL} ...")
    client = Client(config.OPC_URL, timeout=config.TIMEOUT_S)
    client.connect()
    print("Connecté.")
    try:
        variables, _ = parcourir(client) if mode in ("surveiller", "ecriture", "rebond") else (None, 0)
        if mode in ("tout", "inventaire"):
            variables = inventaire(client)
            attributs(client, variables)
        if mode in ("tout", "ecriture"):
            ecritures(client, variables)
        if mode in ("tout", "rebond"):
            rebond(client, variables)
        if mode == "surveiller":
            surveiller(client, variables, duree=duree, compte_a_rebours=3)
    finally:
        client.disconnect()
        print("\nDéconnecté.")


if __name__ == "__main__":
    main()
