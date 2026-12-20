"""
Couche de communication OPC UA avec le PLC S7-1500 (TP §7.2 et §8).

Aucune interface graphique ici : cette classe se teste seule en ligne
de commande, et l'IHM Tkinter (gui.py) ne fait que l'utiliser.

Utilisation en ligne de commande (depuis le dossier du projet) :
    python supervision/opc_client.py          -> lit K,D,L,S,C en continu
    python supervision/opc_client.py 3        -> commande la boisson 3
"""
import sys
import time
from pathlib import Path

# Permet de lancer ce fichier directement (bouton "Run" de VSCode)
# tout en trouvant config.py et logic.py à la racine du projet.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from opcua import Client, ua  # noqa: E402

import config  # noqa: E402
import logic  # noqa: E402


class VariableIntrouvable(Exception):
    """Le PLC répond, mais une variable n'existe pas / n'est pas publiée en OPC UA."""


class CafeClient:
    """Client OPC UA du distributeur : lecture des sorties, envoi d'une commande."""

    def __init__(self, url: str = config.OPC_URL):
        self.url = url
        self.client = Client(url, timeout=config.TIMEOUT_S)
        self.connecte = False

        # On prépare une fois pour toutes les objets "Node" (TP §8.3).
        self._sorties = {t: self.client.get_node(config.node_id(t)) for t in config.SORTIES}
        self._entrees = {t: self.client.get_node(config.node_id(t)) for t in config.ENTREES}
        self._ta_sup = self.client.get_node(config.node_id(config.TAG_TA_SUP))
        self._sel_sup = self.client.get_node(config.node_id(config.TAG_SEL_SUP))

    # --- Connexion (TP §8.2 / §8.5) ----------------------------------------
    def connecter(self):
        self.client.connect()
        self.connecte = True

    def deconnecter(self):
        if self.connecte:
            try:
                self.client.disconnect()
            finally:
                self.connecte = False

    # --- Lecture (TP §8.3) -------------------------------------------------
    def _lire(self, noeuds: dict) -> dict:
        # Lit toutes les variables en UNE seule requête réseau, au lieu d'un
        # aller-retour par variable comme dans le tuto.
        ids = [n.nodeid for n in noeuds.values()]
        resultats = self.client.uaclient.get_attributes(ids, ua.AttributeIds.Value)
        # On vérifie le code qualité de CHAQUE valeur : si la variable n'existe
        # pas dans le PLC, le serveur renvoie "BadNodeIdUnknown" avec une valeur
        # vide, qu'il ne faut surtout pas afficher comme un 0.
        valeurs, erreurs = {}, []
        for tag, r in zip(noeuds.keys(), resultats):
            if r.StatusCode.is_good():
                valeurs[tag] = bool(r.Value.Value)
            else:
                erreurs.append(f"{tag} ({r.StatusCode.name})")
        if erreurs:
            raise VariableIntrouvable("Variables non lisibles : " + ", ".join(erreurs)
                                      + f" -> vérifier le DB '{config.DB_NAME}' dans TIA")
        return valeurs

    def lire_sorties(self) -> dict:
        """-> {'K': bool, 'D': bool, 'L': bool, 'S': bool, 'C': bool}"""
        return self._lire(self._sorties)

    def lire_entrees(self) -> dict:
        """-> {'ta': bool, 't3': bool, ...} (si exposées dans le DB)"""
        return self._lire(self._entrees)

    # --- Écriture (TP §8.4) ------------------------------------------------
    @staticmethod
    def _ecrire(noeud, valeur, type_ua):
        # IMPORTANT : on n'utilise PAS noeud.set_value() comme dans le tuto.
        # set_value() ajoute un horodatage (SourceTimestamp) à la valeur, et
        # le serveur OPC UA des S7-1500 refuse souvent ce type d'écriture
        # (erreur BadWriteNotSupported). Un DataValue "nu" passe toujours.
        dv = ua.DataValue(ua.Variant(valeur, type_ua))
        noeud.set_attribute(ua.AttributeIds.Value, dv)

    def envoyer_selection(self, numero: int):
        """Demande la boisson n° numero : écrit sel_sup PUIS ta_sup = 1."""
        if not 0 <= numero <= 9:
            raise ValueError(f"Boisson {numero} invalide (0..9 attendu)")
        # Ordre important : la sélection d'abord, la validation ensuite,
        # sinon le PLC pourrait servir l'ancienne valeur de sel_sup.
        self._ecrire(self._sel_sup, numero, ua.VariantType.Byte)  # USINT
        self._ecrire(self._ta_sup, True, ua.VariantType.Boolean)

    def relacher(self):
        """ta_sup = 0 : la supervision rend la main au TP700 / au clavier."""
        self._ecrire(self._ta_sup, False, ua.VariantType.Boolean)


# =============================================================================
# Petit programme de test en ligne de commande
# =============================================================================
def _afficher(sorties: dict) -> str:
    leds = " ".join(f"{k}={'1' if v else '0'}" for k, v in sorties.items())
    return f"{leds}   -> {logic.texte_clair(sorties)}"


def main():
    plc = CafeClient()
    print(f"Connexion à {plc.url} ...")
    try:
        plc.connecter()
        print("Connexion OPC UA réussie")

        if len(sys.argv) > 1:
            # Mode commande : python supervision/opc_client.py 3
            n = int(sys.argv[1])
            print(f"Envoi de la boisson {n} ({logic.BOISSONS.get(n, '?')})")
            plc.envoyer_selection(n)
            duree = config.PULSE_S or 2
            fin = time.time() + duree
            while time.time() < fin:
                print(_afficher(plc.lire_sorties()))
                time.sleep(0.5)
            if config.PULSE_S is not None:
                plc.relacher()
                print("ta_sup remis à 0")
            print("Sorties attendues :", _afficher(logic.sorties_attendues(n)))
        else:
            # Mode lecture continue
            print("Lecture continue des sorties (Ctrl+C pour arrêter)")
            while True:
                print(_afficher(plc.lire_sorties()))
                time.sleep(0.5)

    except KeyboardInterrupt:
        print("\nArrêt demandé")
    except VariableIntrouvable as e:
        print(f"Connecté au PLC, MAIS : {e}")
    except Exception as e:
        print(f"Erreur OPC UA : {type(e).__name__} : {e}")
    finally:
        plc.deconnecter()
        print("Déconnecté")


if __name__ == "__main__":
    main()
