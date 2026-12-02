"""Ventana 'Revisar actualizaciones': elegir subastas guardadas (condado + fecha) y
revisar solo esas, para saber cuales se redimieron, vendieron o cancelaron."""
from datetime import date, datetime
import tkinter as tk
from tkinter import ttk, messagebox

from .. import db
from ..analisis import nombre_corto
from . import styles as S

TODOS = "(todos)"


class VentanaActualizaciones(tk.Toplevel):
    def __init__(self, parent, al_elegir):
        super().__init__(parent)
        self.al_elegir = al_elegir
        self.title("Revisar actualizaciones")
        self.configure(bg=S.BLANCO)
        self.geometry("860x600")
        self.transient(parent)
        self.grab_set()
        db.iniciar()
        self.todas = db.subastas(desde=date.today())
        self.vista = []
        self._ui()
        self.filtrar()

    def _ui(self):
        tk.Label(self, text="Elegi que subastas guardadas revisar", bg=S.BLANCO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(self, text="Solo se abren esos dias en el sitio (no se recorre todo el calendario). "
                            "Detecta las que el dueno pago (redimidas), las vendidas, canceladas y "
                            "las nuevas que se agregaron.",
                 bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 9), wraplength=820,
                 justify="left").pack(anchor="w", padx=14, pady=(2, 8))

        f = tk.Frame(self, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1)
        f.pack(fill="x", padx=14)
        estados = sorted({s["estado"] for s in self.todas if s["estado"]})
        self.v_estado = tk.StringVar(value=TODOS)
        self.v_buscar = tk.StringVar()
        self.v_desde = tk.StringVar(value=date.today().strftime("%m/%d/%Y"))
        self.v_hasta = tk.StringVar()

        def lab(t):
            tk.Label(f, text=t, bg=S.GRIS, fg=S.AZUL_OSC,
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=(10, 4), pady=8)
        lab("Estado:")
        cb = ttk.Combobox(f, textvariable=self.v_estado, values=[TODOS] + estados,
                          state="readonly", width=7)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _: self.filtrar())
        lab("Condado:")
        e = ttk.Entry(f, textvariable=self.v_buscar, width=18)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda _: self.filtrar())
        lab("Subasta desde:")
        e = ttk.Entry(f, textvariable=self.v_desde, width=11)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda _: self.filtrar())
        lab("hasta:")
        e = ttk.Entry(f, textvariable=self.v_hasta, width=11)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda _: self.filtrar())

        cols = ("Fecha", "Estado", "Condado", "Guardadas", "Activas", "Ultima revision")
        fr = tk.Frame(self, bg=S.BLANCO)
        fr.pack(fill="both", expand=True, padx=14, pady=(8, 0))
        self.tv = ttk.Treeview(fr, columns=cols, show="headings", selectmode="extended")
        for c, w, anc in (("Fecha", 110, "w"), ("Estado", 60, "w"), ("Condado", 220, "w"),
                          ("Guardadas", 90, "e"), ("Activas", 80, "e"),
                          ("Ultima revision", 160, "w")):
            self.tv.heading(c, text=c)
            self.tv.column(c, width=w, anchor=anc, stretch=c == "Condado")
        self.tv.tag_configure("par", background=S.FILA_PAR)
        self.tv.tag_configure("impar", background=S.FILA_IMPAR)
        sb = ttk.Scrollbar(fr, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.bind("<<TreeviewSelect>>", lambda _: self._contar())

        pie = tk.Frame(self, bg=S.BLANCO)
        pie.pack(fill="x", padx=14, pady=12)
        self.lbl = tk.Label(pie, text="", bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 9))
        self.lbl.pack(side="left")
        ttk.Button(pie, text="Revisar seleccionadas", style="Azul.TButton",
                   command=self.revisar).pack(side="right")
        ttk.Button(pie, text="Seleccionar todas", style="Sec.TButton",
                   command=lambda: self.tv.selection_set(self.tv.get_children())).pack(
            side="right", padx=6)
        ttk.Button(pie, text="Ninguna", style="Sec.TButton",
                   command=lambda: self.tv.selection_remove(self.tv.selection())).pack(side="right")

    @staticmethod
    def _fecha(txt):
        try:
            return datetime.strptime(txt.strip(), "%m/%d/%Y").date().isoformat()
        except ValueError:
            return None

    def filtrar(self):
        est, q = self.v_estado.get(), self.v_buscar.get().strip().lower()
        d, h = self._fecha(self.v_desde.get()), self._fecha(self.v_hasta.get())
        self.vista = [s for s in self.todas
                      if (est == TODOS or s["estado"] == est)
                      and (not q or q in s["condado"].lower())
                      and (not d or s["fecha_subasta"] >= d)
                      and (not h or s["fecha_subasta"] <= h)]
        self.tv.delete(*self.tv.get_children())
        for i, s in enumerate(self.vista):
            f = date.fromisoformat(s["fecha_subasta"])
            rev = (s["ultima_revision"] or "").replace("T", " ")[:16]
            self.tv.insert("", "end", iid=str(i), tags=("par" if i % 2 == 0 else "impar",),
                           values=(f.strftime("%a %m/%d/%Y"), s["estado"],
                                   nombre_corto(s["condado"]), s["total"], s["activas"], rev))
        self._contar()

    def _contar(self):
        sel = [self.vista[int(i)] for i in self.tv.selection()]
        condados = len({s["condado"] for s in sel})
        props = sum(s["total"] for s in sel)
        self.lbl.config(text=f"{len(self.vista)} subastas guardadas  |  elegidas: {len(sel)} dias "
                             f"en {condados} condados ({props} propiedades)")

    def revisar(self):
        sel = [self.vista[int(i)] for i in self.tv.selection()]
        if not sel:
            messagebox.showinfo("Actualizaciones", "Elegi al menos una subasta.", parent=self)
            return
        self.destroy()
        self.al_elegir(sel)
