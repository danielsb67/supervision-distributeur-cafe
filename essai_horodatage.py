"""
Essai sur l'automate réel : quelles écritures OPC UA le serveur du S7-1500 accepte-t-il ?

Le script écrit sel_sup = 3 de trois façons différentes. Il ne touche PAS à ta_sup :
sel_sup seul ne déclenche rien, aucune boisson n'est servie.

    1) set_value()                -> méthode du tutoriel (§8.4), ajoute un horodatage source
    2) DataValue sans horodatage  -> méthode utilisée dans supervision/opc_client.py
    3) entier sans type explicite -> la bibliothèque l'envoie en Int64 au lieu de Byte (USInt)

Lancement, depuis le dossier du projet, PC branché sur l'automate :
    python essai_horodatage.py
Faire une capture du résultat pour le rapport.
"""
from opcua import Client, ua

import config


def essai(numero, description, action):
    try:
        action()
        print(f"{numero}) {description:<34} : accepté")
    except Exception as e:
        print(f"{numero}) {description:<34} : REFUSÉ -> {type(e).__name__} : {e}")


client = Client(config.OPC_URL, timeout=config.TIMEOUT_S)
print(f"Connexion à {config.OPC_URL} ...")
client.connect()
try:
    sel_sup = client.get_node(config.node_id(config.TAG_SEL_SUP))

    essai(1, "set_value() (avec horodatage)",
          lambda: sel_sup.set_value(ua.Variant(3, ua.VariantType.Byte)))

    essai(2, "DataValue sans horodatage (Byte)",
          lambda: sel_sup.set_attribute(ua.AttributeIds.Value,
                                        ua.DataValue(ua.Variant(3, ua.VariantType.Byte))))

    essai(3, "entier sans type (envoyé en Int64)",
          lambda: sel_sup.set_attribute(ua.AttributeIds.Value,
                                        ua.DataValue(ua.Variant(3))))
finally:
    client.disconnect()
    print("Déconnecté")
