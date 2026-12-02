"""Pestana Resumen: indicadores, tabla por condado, top oportunidades y agenda."""
import tkinter as tk
from tkinter import ttk

from .. import analisis as A
from . import styles as S

VISTA_TOP = "Mejores oportunidades (Assessed / Oferta)"


def _tabla(parent, cols, anchos, derecha=(), alto=8):
    fr = tk.Frame(parent, bg=S.BLANCO)
    tv = ttk.Treeview(fr, columns=cols, show="headings", height=alto, selectmode="browse")
    for c in cols:
        tv.heading(c, text=c)
        tv.column(c, width=anchos.get(c, 90), anchor="e" if c in derecha else "w",
                  stretch=c == cols[1])
    tv.tag_configure("par", background=S.FILA_PAR)
    tv.tag_configure("impar", background=S.FILA_IMPAR)
    tv.tag_configure("gris", foreground=S.TXT_SUAVE)
    tv.tag_configure("rojo", foreground="#B3261E")
    sb = ttk.Scrollbar(fr, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    tv.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return fr, tv


def _titulo(parent, txt):
    tk.Label(parent, text=txt, bg=S.BLANCO, fg=S.AZUL_OSC,
             font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))


class PanelResumen(tk.Frame):
    def __init__(self, parent, panel_props, ir_a_propiedades):
        super().__init__(parent, bg=S.BLANCO)
        self.props = panel_props
        self.ir_a_propiedades = ir_a_propiedades
        self.condados, self.top, self.agenda = [], [], []
        self._ui()

    def _ui(self):
        # ----- tarjetas -----
        kp = tk.Frame(self, bg=S.BLANCO)
        kp.pack(fill="x", pady=(2, 10))
        self.kpi = {}
        for i, (k, txt) in enumerate((("propiedades", "PROPIEDADES"),
                                      ("condados", "CONDADOS CON SUBASTAS"),
                                      ("oferta_total", "OFERTA TOTAL"),
                                      ("oferta_prom", "OFERTA PROMEDIO / MEDIANA"),
                                      ("assessed_mayor", "ASSESSED > OFERTA"),
                                      ("proxima", "PROXIMA SUBASTA"))):
            kp.columnconfigure(i, weight=1)
            card = tk.Frame(kp, bg=S.AZUL_CLARO, highlightbackground=S.BORDE, highlightthickness=1)
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            tk.Label(card, text=txt, bg=S.AZUL_CLARO, fg=S.TXT_SUAVE,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=10, pady=(8, 0))
            v = tk.Label(card, text="-", bg=S.AZUL_CLARO, fg=S.AZUL_OSC,
                         font=("Segoe UI", 16, "bold"))
            v.pack(anchor="w", padx=10)
            d = tk.Label(card, text="", bg=S.AZUL_CLARO, fg=S.TXT_SUAVE, font=("Segoe UI", 8))
            d.pack(anchor="w", padx=10, pady=(0, 8))
            self.kpi[k] = (v, d)

        self.v_solo_vista = tk.BooleanVar(value=False)
        op = tk.Frame(self, bg=S.BLANCO)
        op.pack(fill="x", pady=(0, 8))
        ttk.Checkbutton(op, text="Calcular solo con lo filtrado en Propiedades",
                        variable=self.v_solo_vista, command=self.refrescar,
                        style="Blanco.TCheckbutton").pack(side="left")
        tk.Label(op, text="Doble clic en cualquier fila para verla en Propiedades",
                 bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 8)).pack(side="right")

        # ----- por condado | top oportunidades -----
        medio = tk.Frame(self, bg=S.BLANCO)
        medio.pack(fill="both", expand=True)
        medio.columnconfigure(0, weight=3)
        medio.columnconfigure(1, weight=2)
        medio.rowconfigure(0, weight=1)
        medio.rowconfigure(1, weight=1)

        c1 = tk.Frame(medio, bg=S.BLANCO)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 10))
        _titulo(c1, "POR CONDADO")
        self.cols_cond = ("Estado", "Condado", "Estatus", "Props", "Oferta prom", "Oferta min",
                          "Mejor V/O", "Assessed > Oferta", "Dias de subasta", "Proxima")
        fr, self.tv_cond = _tabla(c1, self.cols_cond,
                                  {"Estado": 60, "Condado": 150, "Estatus": 150, "Props": 55,
                                   "Oferta prom": 90, "Oferta min": 80, "Mejor V/O": 75,
                                   "Assessed > Oferta": 120, "Dias de subasta": 105, "Proxima": 85},
                                  derecha={"Props", "Oferta prom", "Oferta min", "Mejor V/O",
                                           "Assessed > Oferta", "Dias de subasta"})
        fr.pack(fill="both", expand=True)
        self.orden_cond = ("Props", True)
        for c in self.cols_cond:
            self.tv_cond.heading(c, text=c, command=lambda col=c: self._ordenar_cond(col))
        self.tv_cond.bind("<Double-1>", self._doble_condado)

        c2 = tk.Frame(medio, bg=S.BLANCO)
        c2.grid(row=0, column=1, sticky="nsew", pady=(0, 10))
        _titulo(c2, "TOP 15 OPORTUNIDADES (ASSESSED / OFERTA)")
        cols_top = ("#", "Condado", "Opening Bid", "Assessed", "V/O", "Fecha")
        fr, self.tv_top = _tabla(c2, cols_top, {"#": 30, "Condado": 130, "Opening Bid": 85,
                                                "Assessed": 90, "V/O": 60, "Fecha": 80},
                                 derecha={"#", "Opening Bid", "Assessed", "V/O"})
        fr.pack(fill="both", expand=True)
        self.tv_top.bind("<Double-1>", self._doble_top)

        c3 = tk.Frame(medio, bg=S.BLANCO)
        c3.grid(row=1, column=0, columnspan=2, sticky="nsew")
        _titulo(c3, "AGENDA DE SUBASTAS")
        cols_ag = ("Fecha", "Condado", "Estado", "Hora", "Dias", "Props", "Oferta total")
        fr, self.tv_ag = _tabla(c3, cols_ag, {"Fecha": 110, "Condado": 200, "Estado": 60,
                                              "Hora": 110, "Dias": 60, "Props": 60,
                                              "Oferta total": 110},
                                derecha={"Dias", "Props", "Oferta total"})
        fr.pack(fill="both", expand=True)
        self.tv_ag.bind("<Double-1>", self._doble_agenda)

    # ==================== datos ====================
    def refrescar(self, resumenes=None):
        if resumenes is not None:
            self.resumenes = resumenes
        resumenes = getattr(self, "resumenes", [])
        filas = self.props.mostrados if self.v_solo_vista.get() else self.props.todas
        t = A.totales(filas)

        self._kpi("propiedades", f"{t['propiedades']:,}",
                  f"{t['con_assessed']:,} con Assessed Value")
        ok = sum(1 for r in resumenes if r.get("Estatus") == "ok")
        self._kpi("condados", f"{t['condados']:,}",
                  f"{ok} de {len(resumenes)} revisados" if resumenes else "")
        self._kpi("oferta_total", A.fmt_dinero(t["oferta_total"]) if filas else "-",
                  f"min {A.fmt_dinero(t['oferta_min'])}  max {A.fmt_dinero(t['oferta_max'])}"
                  if filas else "")
        self._kpi("oferta_prom", A.fmt_dinero(t["oferta_prom"]) or "-",
                  f"mediana {A.fmt_dinero(t['oferta_mediana'])}" if filas else "")
        pct = (100 * t["assessed_mayor"] / t["con_assessed"]) if t["con_assessed"] else 0
        self._kpi("assessed_mayor", f"{t['assessed_mayor']:,}",
                  f"{pct:.0f}% de las que tienen Assessed  |  V/O mediana "
                  f"{t['ratio_mediana']:.1f}x" if t["ratio_mediana"] else "")
        prox = t["proxima"]
        self._kpi("proxima", prox.strftime("%m/%d/%Y") if prox else "-",
                  "" if not prox else f"en {(prox - A.date.today()).days} dias")

        self.condados = A.por_condado(filas, [] if self.v_solo_vista.get() else resumenes)
        self._llenar_condados()

        self.top = sorted((r for r in filas if r["_ratio"] is not None),
                          key=lambda r: r["_ratio"], reverse=True)[:15]
        self.tv_top.delete(*self.tv_top.get_children())
        for i, r in enumerate(self.top):
            self.tv_top.insert("", "end", iid=str(i), tags=("par" if i % 2 == 0 else "impar",),
                               values=(i + 1, r.get("Condado"), A.fmt_dinero(r["_bid"]),
                                       A.fmt_dinero(r["_assessed"]), r[A.COL_RATIO],
                                       r["_fecha"].strftime("%m/%d/%Y") if r["_fecha"] else ""))

        self.agenda = A.por_fecha(filas)
        self.tv_ag.delete(*self.tv_ag.get_children())
        for i, a in enumerate(self.agenda):
            self.tv_ag.insert("", "end", iid=str(i), tags=("par" if i % 2 == 0 else "impar",),
                              values=(a["Fecha"], a["Condado"], a["Estado"], a["Hora"],
                                      a["Dias"], a["Props"], A.fmt_dinero(a["Oferta total"])))

    def _kpi(self, k, valor, detalle):
        v, d = self.kpi[k]
        v.config(text=valor)
        d.config(text=detalle)

    def _llenar_condados(self):
        col, desc = self.orden_cond
        con = [c for c in self.condados if c.get(col) not in (None, "")]
        sin = [c for c in self.condados if c.get(col) in (None, "")]
        con.sort(key=lambda c: c[col] if not isinstance(c[col], str) else c[col].lower(),
                 reverse=desc)
        self.condados = con + sin
        self.tv_cond.delete(*self.tv_cond.get_children())
        for i, c in enumerate(self.condados):
            tag = ("rojo" if c["Estatus"] not in ("ok", "sin subastas disponibles", "")
                   else "gris" if not c["Props"] else ("par" if i % 2 == 0 else "impar"))
            self.tv_cond.insert("", "end", iid=str(i), tags=(tag,), values=(
                c["Estado"], c["Condado"], c["Estatus"], c["Props"],
                A.fmt_dinero(c["Oferta prom"]), A.fmt_dinero(c["Oferta min"]),
                f'{c["Mejor V/O"]:.1f}x' if c["Mejor V/O"] is not None else "",
                c["Assessed > Oferta"], c["Dias de subasta"],
                c["Proxima"].strftime("%m/%d/%Y") if c["Proxima"] else ""))

    def _ordenar_cond(self, col):
        actual, desc = self.orden_cond
        self.orden_cond = (col, not desc if actual == col else col not in ("Estado", "Condado", "Estatus"))
        self._llenar_condados()

    # ==================== navegacion ====================
    def _doble_condado(self, _):
        sel = self.tv_cond.selection()
        if sel:
            c = self.condados[int(sel[0])]
            self.props.filtrar_condado(c["Estado"], c["Condado"], VISTA_TOP)
            self.ir_a_propiedades()

    def _doble_top(self, _):
        sel = self.tv_top.selection()
        if sel:
            r = self.top[int(sel[0])]
            self.props.filtrar_condado(None, None, VISTA_TOP)
            self.ir_a_propiedades()
            self.props.seleccionar(A.clave(r))

    def _doble_agenda(self, _):
        sel = self.tv_ag.selection()
        if sel:
            a = self.agenda[int(sel[0])]
            self.props.filtrar_condado(a["Estado"], a["Condado"])
            if a["_fecha"]:
                txt = a["_fecha"].strftime("%m/%d/%Y")
                self.props.v_f_desde.set(txt)
                self.props.v_f_hasta.set(txt)
                self.props.aplicar()
            self.ir_a_propiedades()
