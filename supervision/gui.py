"""
IHM de supervision Tkinter du distributeur à café (TP §7.2).

    python supervision/gui.py

Architecture (2 threads) :

    [Thread Tkinter]  --- file "commandes" --->  [Thread OPC UA]  <--->  PLC
          ^                                            |
          +------------- file "evenements" ------------+

- Le thread OPC UA (classe PlcWorker) fait TOUT le dialogue réseau :
  connexion/reconnexion, lecture cyclique, écritures, fin d'impulsion.
- Le thread Tkinter ne fait QUE de l'affichage. Il ne touche jamais au
  réseau (sinon la fenêtre gèle pendant un timeout), et le worker ne touche
  jamais aux widgets (Tkinter n'est pas thread-safe).
- Les deux communiquent uniquement par deux queue.Queue.
"""
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import logic  # noqa: E402
from supervision.opc_client import CafeClient, VariableIntrouvable  # noqa: E402

# Couleurs
VERT, ROUGE, ORANGE, GRIS = "#2e9e44", "#c62828", "#ef8f00", "#9e9e9e"
LED_ON = "#43d65a"   # voyant allumé (vert)
LED_OFF = "#d9d9d9"  # voyant éteint (gris)


# =============================================================================
# Thread de communication
# =============================================================================
class PlcWorker(threading.Thread):
    def __init__(self, commandes: queue.Queue, evenements: queue.Queue):
        super().__init__(daemon=True)
        self.commandes = commandes
        self.evenements = evenements
        self.stop_event = threading.Event()
        self.plc = None
        self.fin_impulsion = None   # instant où ta_sup doit repasser à 0
        self.lire_entrees = config.LIRE_ENTREES

    def emettre(self, type_evt, donnee=None):
        self.evenements.put((type_evt, donnee))

    def run(self):
        while not self.stop_event.is_set():
            if self.plc is None or not self.plc.connecte:
                self._tenter_connexion()
                continue
            try:
                self._traiter_commandes()
                self._gerer_impulsion()
                self._lire_etat()
            except VariableIntrouvable as e:
                # Le PLC répond mais les variables n'existent pas : on reste
                # connecté et on réessaie au cycle suivant.
                self.emettre("variables", str(e))
            except Exception as e:
                # Câble débranché, PLC en STOP, ... -> on repart en reconnexion
                self.emettre("deconnecte", f"{type(e).__name__} : {e}")
                self._fermer()
            self.stop_event.wait(config.PERIODE_LECTURE_S)
        # Sortie propre : on ne laisse pas ta_sup bloqué à 1 derrière nous.
        if self.plc and self.plc.connecte and self.fin_impulsion is not None:
            try:
                self.plc.relacher()
            except Exception:
                pass
        self._fermer()

    def _tenter_connexion(self):
        self.emettre("connexion", config.OPC_URL)
        try:
            self.plc = CafeClient()
            self.plc.connecter()
            self.emettre("connecte", config.OPC_URL)
        except Exception as e:
            self.emettre("deconnecte", f"{type(e).__name__} : {e}")
            self._fermer()
            self.stop_event.wait(2)  # on réessaie dans 2 s

    def _fermer(self):
        if self.plc:
            try:
                self.plc.deconnecter()
            except Exception:
                pass

    def _traiter_commandes(self):
        while True:
            try:
                cmd, arg = self.commandes.get_nowait()
            except queue.Empty:
                return
            if cmd == "selection":
                self.plc.envoyer_selection(arg)
                self.emettre("info", f"Commande envoyée : {arg} - {logic.BOISSONS[arg]}")
                # Impulsion : on mémorise QUAND relâcher (pas de sleep ici !)
                if config.PULSE_S is not None:
                    self.fin_impulsion = time.monotonic() + config.PULSE_S
                else:
                    self.fin_impulsion = None
            elif cmd == "relacher":
                self.plc.relacher()
                self.fin_impulsion = None
                self.emettre("info", "ta_sup = 0 (la main est rendue au TP700)")

    def _gerer_impulsion(self):
        if self.fin_impulsion is not None and time.monotonic() >= self.fin_impulsion:
            self.plc.relacher()
            self.fin_impulsion = None
            self.emettre("info", "Fin d'impulsion : ta_sup = 0")

    def _lire_etat(self):
        etat = {"sorties": self.plc.lire_sorties(), "entrees": None}
        if self.lire_entrees:
            try:
                etat["entrees"] = self.plc.lire_entrees()
            except Exception as e:
                # Variables ta..t0 non exposées dans le DB : pas grave, on arrête de les lire
                self.lire_entrees = False
                self.emettre("info", f"Entrées ta..t0 non lisibles, ignorées ({type(e).__name__})")
        self.emettre("etat", etat)


# =============================================================================
# Fenêtre Tkinter
# =============================================================================
class Application(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Supervision distributeur à café - OPC UA")
        self.resizable(False, False)

        self.commandes = queue.Queue()
        self.evenements = queue.Queue()
        self.worker = PlcWorker(self.commandes, self.evenements)

        self._construire()
        self.protocol("WM_DELETE_WINDOW", self._quitter)
        self.worker.start()
        self.after(100, self._depiler_evenements)

    # --- Construction des widgets ------------------------------------------
    def _construire(self):
        pad = {"padx": 8, "pady": 4}

        # Bandeau de connexion
        haut = tk.Frame(self)
        haut.pack(fill="x", **pad)
        self.lbl_cnx = tk.Label(haut, text="  Démarrage...  ", bg=GRIS, fg="white",
                                font=("Segoe UI", 10, "bold"))
        self.lbl_cnx.pack(side="left")
        tk.Label(haut, text=config.OPC_URL, fg="#555").pack(side="left", padx=8)

        # Sélection de boisson : 10 boutons (TP §7.2 "sélectionner 0..9")
        cadre_sel = tk.LabelFrame(self, text=" Choisir une boisson ", font=("Segoe UI", 10, "bold"))
        cadre_sel.pack(fill="x", **pad)
        self.boutons = []
        for n, nom in logic.BOISSONS.items():
            b = tk.Button(cadre_sel, text=f"{n}  {nom}", width=26, anchor="w",
                          command=lambda n=n: self._commander(n))
            b.grid(row=n % 5, column=n // 5, padx=4, pady=2)
            self.boutons.append(b)
        self.btn_stop = tk.Button(cadre_sel, text="Arrêter (ta_sup = 0)", bg="#ffcdd2",
                                  command=self._relacher)
        self.btn_stop.grid(row=5, column=0, columnspan=2, sticky="we", padx=4, pady=6)

        # Voyants K D L S C (TP §5.4 / §7.2)
        cadre_led = tk.LabelFrame(self, text=" Sorties du PLC ", font=("Segoe UI", 10, "bold"))
        cadre_led.pack(fill="x", **pad)
        self.leds = {}
        for i, tag in enumerate(config.SORTIES):
            c = tk.Canvas(cadre_led, width=46, height=46, highlightthickness=0)
            c.grid(row=0, column=i, padx=10, pady=(6, 0))
            rond = c.create_oval(4, 4, 42, 42, fill=LED_OFF, outline="#555", width=2)
            c.create_text(23, 23, text=tag, font=("Segoe UI", 12, "bold"))
            tk.Label(cadre_led, text=logic.INGREDIENTS[tag]).grid(row=1, column=i, pady=(0, 6))
            self.leds[tag] = (c, rond)

        # Texte clair
        self.lbl_boisson = tk.Label(self, text="Aucune boisson en cours",
                                    font=("Segoe UI", 13, "bold"), fg="#333")
        self.lbl_boisson.pack(**pad)

        # Entrées effectives (diagnostic : d'où vient la commande ?)
        self.lbl_entrees = tk.Label(self, text="", font=("Consolas", 10), fg="#555")
        self.lbl_entrees.pack()

        # Journal
        self.journal = tk.Listbox(self, height=6, width=70, font=("Consolas", 9))
        self.journal.pack(**pad)

        self._activer_commandes(False)

    # --- Actions utilisateur -> file de commandes --------------------------
    def _commander(self, n):
        self.commandes.put(("selection", n))

    def _relacher(self):
        self.commandes.put(("relacher", None))

    # --- Événements du worker -> affichage ---------------------------------
    def _depiler_evenements(self):
        try:
            while True:
                type_evt, donnee = self.evenements.get_nowait()
                self._traiter(type_evt, donnee)
        except queue.Empty:
            pass
        self.after(100, self._depiler_evenements)  # on se replanifie

    def _traiter(self, type_evt, donnee):
        if type_evt == "connexion":
            self._bandeau("Connexion...", ORANGE)
        elif type_evt == "connecte":
            self._bandeau("Connecté", VERT)
            self._activer_commandes(True)
            self._log(f"Connecté à {donnee}")
        elif type_evt == "deconnecte":
            self._bandeau("Déconnecté", ROUGE)
            self._activer_commandes(False)
            self._eteindre_leds()
            self._log(f"Déconnecté - {donnee}")
        elif type_evt == "variables":
            self._bandeau("Connecté - variables introuvables", ORANGE)
            self._eteindre_leds()
            self.lbl_boisson.config(text="Variables absentes du PLC (voir journal)")
            self._log(donnee)
        elif type_evt == "info":
            self._log(donnee)
        elif type_evt == "etat":
            self._bandeau("Connecté", VERT)
            self._afficher_etat(donnee)

    def _afficher_etat(self, etat):
        sorties = etat["sorties"]
        for tag, (canvas, rond) in self.leds.items():
            canvas.itemconfig(rond, fill=LED_ON if sorties[tag] else LED_OFF)
        self.lbl_boisson.config(text=logic.texte_clair(sorties))
        e = etat["entrees"]
        if e:
            bits = " ".join(f"{k}={int(v)}" for k, v in e.items())
            self.lbl_entrees.config(text=f"Entrées effectives : {bits}")

    # --- Utilitaires d'affichage -------------------------------------------
    def _bandeau(self, texte, couleur):
        self.lbl_cnx.config(text=f"  {texte}  ", bg=couleur)

    def _activer_commandes(self, actif):
        etat = "normal" if actif else "disabled"
        for b in self.boutons + [self.btn_stop]:
            b.config(state=etat)

    def _eteindre_leds(self):
        for canvas, rond in self.leds.values():
            canvas.itemconfig(rond, fill=LED_OFF)
        self.lbl_boisson.config(text="PLC non joignable")
        self.lbl_entrees.config(text="")

    def _log(self, texte):
        # On évite de spammer le journal avec le même message de reconnexion
        derniere = self.journal.get("end") if self.journal.size() else ""
        ligne = f"{time.strftime('%H:%M:%S')}  {texte}"
        if derniere[10:] == ligne[10:]:
            return
        self.journal.insert("end", ligne)
        self.journal.see("end")
        if self.journal.size() > 200:
            self.journal.delete(0)

    def _quitter(self):
        self.worker.stop_event.set()
        self.worker.join(timeout=config.TIMEOUT_S + 1)
        self.destroy()


if __name__ == "__main__":
    # Affichage net sur les écrans Windows zoomés à 125 % / 150 %
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    Application().mainloop()
