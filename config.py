"""
Configuration de la supervision du distributeur à café.

C'est le seul fichier à modifier pour changer de banc ou de serveur OPC UA :
tout le reste du code lit ses paramètres ici.
"""
import os

# --- Réseau / OPC UA (sujet §5.1 et §8.2) ------------------------------------
PLC_IP = "169.254.6.100"
PLC_PORT = 4840

# Une variable d'environnement permet de viser un autre serveur sans toucher au code
# (par exemple le simulateur, voir simulateur_plc.py) :
#   $env:CAFE_OPC_URL = "opc.tcp://127.0.0.1:4840"
OPC_URL = os.environ.get("CAFE_OPC_URL", f"opc.tcp://{PLC_IP}:{PLC_PORT}")

# Délai maximal (secondes) pour une connexion ou une requête OPC UA.
TIMEOUT_S = 4

# --- Adressage des variables (sujet §8.3) -------------------------------------
# NodeId Siemens : ns=3;s="<NomDuDB>"."<NomVariable>"
# Le nom du DB doit être identique à celui de TIA Portal, casse comprise.
NAMESPACE = 3
DB_NAME = "DB_OPCUA"

# Sorties boisson, en lecture (sujet §7.1)
SORTIES = ["K", "D", "L", "S", "C"]

# Entrées effectives de la logique, en lecture seule (sujet §7.1).
# Mettre LIRE_ENTREES à False si elles ne sont pas exposées dans le DB.
LIRE_ENTREES = True
ENTREES = ["ta", "t3", "t2", "t1", "t0"]

# Commande de supervision, en écriture (sujet §6.2)
TAG_TA_SUP = "ta_sup"    # BOOL
TAG_SEL_SUP = "sel_sup"  # USINT, donc type OPC UA "Byte"

# --- Comportement de la commande ---------------------------------------------
# Durée pendant laquelle ta_sup reste à 1 après un clic, en secondes.
#   - un nombre (ex. 2) : impulsion, ta_sup repasse à 0 tout seul ensuite,
#                         ce qui rend la main au TP700 et au clavier ;
#   - None              : ta_sup reste à 1 jusqu'au clic sur « Arrêter ».
PULSE_S = 2

# Période de lecture des sorties par l'application Python (secondes).
PERIODE_LECTURE_S = 0.2


def node_id(tag: str) -> str:
    """Construit le NodeId OPC UA complet d'une variable du DB."""
    return f'ns={NAMESPACE};s="{DB_NAME}"."{tag}"'
