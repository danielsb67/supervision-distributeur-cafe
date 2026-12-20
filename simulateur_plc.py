"""
Simulateur de l'automate du distributeur à café (serveur OPC UA local).

Sert UNIQUEMENT à travailler chez soi, sans le vrai S7-1500.
Il expose les mêmes variables que le DB_OPCUA du PLC, avec les mêmes NodeId
(ns=3;s="DB_OPCUA"."K", ...), et applique le décodage de sel_sup et les 5 équations.

Lancement (terminal 1, depuis le dossier du projet) :
    python simulateur_plc.py

Puis, dans un autre terminal, pointer les clients vers ce simulateur :
    $env:CAFE_OPC_URL = "opc.tcp://127.0.0.1:4840"
    python supervision\\gui.py

Arrêt : Ctrl+C.
Les captures faites avec ce simulateur doivent être légendées « serveur de simulation ».
"""
import time

from opcua import Server, ua

import config
import logic

URL = "opc.tcp://127.0.0.1:4840"

server = Server()
server.set_endpoint(URL)
server.set_server_name("Simulateur PLC distributeur a cafe")
server.set_security_policy([ua.SecurityPolicyType.NoSecurity])

# Le PLC Siemens range ses variables dans l'espace de noms n°3 :
# on enregistre deux espaces pour retomber sur le même index.
server.register_namespace("urn:simulateur:cafe")
ns = server.register_namespace("http://www.siemens.com/simatic-s7-opcua")
assert ns == config.NAMESPACE, f"namespace {ns} au lieu de {config.NAMESPACE}"

db = server.nodes.objects.add_folder(ua.NodeId("DB_OPCUA", ns), "DB_OPCUA")


def variable(tag, valeur, type_ua, inscriptible=False):
    nid = ua.NodeId(f'"{config.DB_NAME}"."{tag}"', ns)
    v = db.add_variable(nid, tag, ua.Variant(valeur, type_ua))
    if inscriptible:
        v.set_writable()
    return v


sorties = {t: variable(t, False, ua.VariantType.Boolean) for t in config.SORTIES}
entrees = {t: variable(t, False, ua.VariantType.Boolean) for t in config.ENTREES}
ta_sup = variable(config.TAG_TA_SUP, False, ua.VariantType.Boolean, inscriptible=True)
sel_sup = variable(config.TAG_SEL_SUP, 0, ua.VariantType.Byte, inscriptible=True)

server.start()
print(f"Simulateur PLC démarré sur {URL}  (Ctrl+C pour arrêter)")

dernier = None
try:
    while True:
        # Même logique que le PLC : si ta_sup = 1, on décode sel_sup, sinon rien.
        sel = int(sel_sup.get_value())
        e = logic.decoder(sel) if ta_sup.get_value() else logic.decoder(-1)
        s = logic.equations(**e)
        for t, n in entrees.items():
            n.set_value(ua.Variant(e[t], ua.VariantType.Boolean))
        for t, n in sorties.items():
            n.set_value(ua.Variant(s[t], ua.VariantType.Boolean))
        if s != dernier:
            print(time.strftime("%H:%M:%S"), " ".join(f"{k}={int(v)}" for k, v in s.items()),
                  "->", logic.texte_clair(s), flush=True)
            dernier = s
        time.sleep(0.05)   # un "cycle automate" de 50 ms
except KeyboardInterrupt:
    print("\nArrêt du simulateur")
finally:
    server.stop()
