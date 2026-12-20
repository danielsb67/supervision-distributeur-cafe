# Supervision d'un distributeur à café par OPC UA

TP1 « Distributeur à café », M2 Supervision, Faculté de physique et ingénierie, Université de Strasbourg.
Auteurs : Daniel BAL, Dylan CLAVE (M2 MESI). Encadrant : M. Pierre-Paul ZEIL.

Ce dépôt contient les fichiers annexes du rapport : l'application Python de supervision, le flow
Node-RED et les scripts de test. La partie TIA Portal (automate S7-1500 et pupitre TP700) est décrite
dans le rapport.

## Principe

Trois interfaces pilotent la même machine en même temps : le pupitre TP700, une application Python
(Tkinter) et un tableau de bord Node-RED. Les deux applications sur PC sont des clients OPC UA de
l'automate.

```
 Python (Tkinter) ─┐
                   ├── OPC UA, port 4840 ──►  S7-1500 (169.254.6.100)  ◄── TP700 (169.254.6.110)
 Node-RED ─────────┘                          décode et décide des sorties
```

Pour éviter les conflits d'écriture, la supervision n'écrit jamais les entrées de la logique.
Elle dépose une demande : `sel_sup` (numéro de boisson, 0 à 9) puis `ta_sup` (validation).
L'automate décode la demande et reste le seul à écrire K, D, L, S, C.

## Contenu

| Fichier | Rôle |
|---|---|
| `config.py` | Adresse de l'automate, nom du DB, durée d'impulsion. Seul fichier à adapter. |
| `logic.py` | Noms des boissons, décodage de `sel_sup`, cinq équations, reconnaissance d'une boisson. Sans réseau. |
| `supervision/opc_client.py` | Client OPC UA (connexion, lecture groupée, écriture typée). Utilisable en ligne de commande. |
| `supervision/gui.py` | Interface Tkinter : 10 boutons, 5 voyants, texte clair, journal, reconnexion automatique. |
| `nodered/flows.json` | Flow Node-RED : lecture par abonnement, commande, tableau de bord. |
| `simulateur_plc.py` | Faux automate OPC UA local, pour tester sans le banc. |
| `essai_horodatage.py` | Essai sur l'automate : quelles écritures le serveur OPC UA accepte-t-il ? |
| `diag_ta_sup.py` | Diagnostic : inventaire des variables, droits d'accès, écritures, surveillance. |

## Installation

Python 3.10 ou plus récent.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Le message « cryptography is not installed » est sans conséquence : le banc utilise la politique de
sécurité « None ».

## Utilisation

**Sans automate**, avec le simulateur (deux terminaux, venv activé dans chacun) :

```powershell
# Terminal 1
python simulateur_plc.py

# Terminal 2
$env:CAFE_OPC_URL = "opc.tcp://127.0.0.1:4840"
python supervision\gui.py
```

**Sur le banc** (PC en 169.254.6.120, masque 255.255.0.0, serveur OPC UA de la CPU activé, accès
invité sans sécurité) :

```powershell
python supervision\opc_client.py        # lit K, D, L, S, C en continu
python supervision\opc_client.py 3      # commande la boisson 3 (café au lait sucré)
python supervision\gui.py               # interface graphique
```

**Node-RED** (palettes `node-red-contrib-opcua` et `@flowfuse/node-red-dashboard`) :
menu ☰ > Import > `nodered/flows.json` > Deploy. Tableau de bord : `http://127.0.0.1:1880/dashboard/cafe`.
L'adresse de l'automate se règle dans le nœud de configuration « PLC S7-1510 ».

## Adaptation au banc

- Le nom du DB doit être identique à celui de TIA Portal, casse comprise. Si le DB ne s'appelle pas
  `DB_OPCUA`, modifier `DB_NAME` dans `config.py` et la constante `DB` dans les trois nœuds *function*
  du flow (« Variables à surveiller », « Commande supervision », « Relâcher ta_sup »).
- La durée d'impulsion de `ta_sup` est `PULSE_S` dans `config.py` et `PULSE_MS` dans le nœud
  « Fin d'impulsion ta_sup ».

## Choix techniques

- **Écriture sans horodatage.** `set_value()` du tutoriel ajoute un horodatage source, que le serveur
  OPC UA du S7-1500 refuse (`BadWriteNotSupported`). Le client envoie un `DataValue` ne contenant que
  la valeur. `essai_horodatage.py` permet de le vérifier sur l'automate.
- **Types explicites.** `sel_sup` est envoyé en `Byte` (USInt) et `ta_sup` en `Boolean`. Un entier
  Python serait envoyé en `Int64` et refusé (`BadTypeMismatch`).
- **Lecture groupée et contrôle de qualité.** Les cinq sorties sont lues en une requête (valeurs prises
  au même instant) et le code d'état de chaque valeur est vérifié. Une variable inexistante lève
  `VariableIntrouvable` au lieu d'être affichée comme un 0.
- **Interface non bloquante.** Un fil de communication fait tout le dialogue avec l'automate. Il
  échange avec le fil Tkinter par deux `queue.Queue`. La fin d'impulsion est planifiée avec
  `time.monotonic()`, sans `sleep`.
- **Ordre de commande.** `sel_sup` est écrit avant `ta_sup`, pour qu'un cycle de l'automate ne serve
  pas l'ancienne boisson. `ta_sup` repasse à 0 après l'impulsion pour rendre la main au TP700.

## Tests réalisés

- `logic.py` comparé aux dix lignes de la table de vérité du sujet : 10 sur 10.
- Client Python et flow Node-RED sur le simulateur : dix boissons, impulsion, reconnexion après coupure.
- Sur l'automate réel : connexion OPC UA sans sécurité, parcours de l'espace d'adressage, lecture et
  écriture de `ta_sup` et `sel_sup` avec le code d'état `Good` (`diag_ta_sup.py`).

Les résultats détaillés et les captures sont dans le rapport. Les captures faites avec le simulateur
sont légendées comme telles.

## Limites

- Sécurité : accès invité et politique « None », acceptables sur un banc isolé seulement.
- Pendant l'impulsion de 2 s, un autre client peut réécrire `sel_sup`. Un acquittement par l'automate
  résoudrait ce cas.
- La bibliothèque `opcua` n'est plus maintenue ; son successeur est `asyncua`.

## Outils

Le code a été écrit avec l'aide de l'assistant Claude (Anthropic), puis testé sur simulateur et sur le
banc. La démarche est décrite dans le rapport (section « Démarche et utilisation de l'IA »).
