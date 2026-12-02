"""Pestana Calendario: todas las subastas de todos los condados en un solo mes."""
import calendar
from datetime import date
import tkinter as tk
from tkinter import ttk

from .. import analisis as A
from . import styles as S

MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre")
DIAS = ("Dom", "Lun", "Mar", "Mie", "Jue", "Vie", "Sab")
ALTO_LINEA = 14                 # px por renglon de condado dentro de la casilla
TODOS = "(todos)"


def _color(props):
    if props == 0:
        return S.BLANCO
    if props <= 10:
        return "#EAF2FD"
    if props <= 40:
        return "#D2E3F9"
    return "#B3CFF3"


def _hora(txt):
    """'09:00 AM ET' -> '9:00a'"""
    partes = str(txt or "").split()
    if len(partes) < 2:
        return str(txt or "")
    h = partes[0].lstrip("0") or "0"
    return h + partes[1][0].lower()


class PanelCalendario(tk.Frame):
    def __init__(self, parent, panel_props, ir_a_propiedades):
        super().__init__(parent, bg=S.BLANCO)
        self.props = panel_props
        self.ir_a_propiedades = ir_a_propiedades
        self.mes = date.today().replace(day=1)
        self.dias = {}
        self.elegido = None
        self._auto_mes = True           # salta solo al primer mes con subastas
        self.lineas = 3                 # se recalcula segun el alto de las casillas
        self._redibujo = None
        self._ui()

    # ==================== UI ====================
    def _ui(self):
        cab = tk.Frame(self, bg=S.BLANCO)
        cab.pack(fill="x", pady=(2, 8))
        ttk.Button(cab, text="◀", width=3, style="Sec.TButton",
                   command=lambda: self.mover(-1)).pack(side="left")
        self.lbl_mes = tk.Label(cab, text="", width=18, bg=S.BLANCO, fg=S.AZUL_OSC,
                                font=("Segoe UI", 15, "bold"))
        self.lbl_mes.pack(side="left", padx=6)
        ttk.Button(cab, text="▶", width=3, style="Sec.TButton",
                   command=lambda: self.mover(1)).pack(side="left")
        ttk.Button(cab, text="Hoy", style="Sec.TButton",
                   command=self.ir_hoy).pack(side="left", padx=(10, 0))
        ttk.Button(cab, text="Proxima subasta", style="Sec.TButton",
                   command=self.ir_proxima).pack(side="left", padx=(6, 0))

        self.v_solo_vista = tk.BooleanVar(value=False)
        ttk.Checkbutton(cab, text="Solo lo filtrado en Propiedades", variable=self.v_solo_vista,
                        style="Blanco.TCheckbutton", command=self.refrescar).pack(side="right")
        self.v_estado = tk.StringVar(value=TODOS)
        self.cb_estado = ttk.Combobox(cab, textvariable=self.v_estado, values=[TODOS],
                                      state="readonly", width=8)
        self.cb_estado.pack(side="right", padx=(4, 14))
        self.cb_estado.bind("<<ComboboxSelected>>", lambda _: self.refrescar())
        tk.Label(cab, text="Estado:", bg=S.BLANCO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(side="right")
        self.lbl_mes_tot = tk.Label(cab, text="", bg=S.BLANCO, fg=S.TXT_SUAVE,
                                    font=("Segoe UI", 9))
        self.lbl_mes_tot.pack(side="left", padx=16)

        cuerpo = tk.Frame(self, bg=S.BLANCO)
        cuerpo.pack(fill="both", expand=True)
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(0, weight=1)

        # ----- cuadricula del mes -----
        self.grid_mes = tk.Frame(cuerpo, bg=S.BORDE)
        self.grid_mes.grid(row=0, column=0, sticky="nsew")
        for c, nombre in enumerate(DIAS):
            self.grid_mes.columnconfigure(c, weight=1, uniform="dia")
            tk.Label(self.grid_mes, text=nombre, bg=S.AZUL, fg=S.BLANCO,
                     font=("Segoe UI", 9, "bold"), pady=5).grid(
                row=0, column=c, sticky="nsew", padx=(0, 1), pady=(0, 1))
        self.celdas = []
        self.grid_mes.bind("<Configure>", self._al_redimensionar)
        for f in range(6):
            self.grid_mes.rowconfigure(f + 1, weight=1, uniform="sem")
            fila = []
            for c in range(7):
                cel = tk.Frame(self.grid_mes, bg=S.BLANCO, highlightthickness=2,
                               highlightbackground=S.BLANCO, cursor="hand2")
                cel.grid(row=f + 1, column=c, sticky="nsew", padx=(0, 1), pady=(0, 1))
                num = tk.Label(cel, anchor="w", bg=S.BLANCO, font=("Segoe UI", 10, "bold"))
                num.pack(fill="x", padx=5, pady=(2, 0))
                txt = tk.Label(cel, anchor="nw", justify="left", bg=S.BLANCO, fg=S.TXT,
                               font=("Segoe UI", 8))
                txt.pack(fill="both", expand=True, padx=5)
                pie = tk.Label(cel, anchor="w", bg=S.BLANCO, fg=S.AZUL_OSC,
                               font=("Segoe UI", 8, "bold"))
                pie.pack(fill="x", padx=5, pady=(0, 2))
                for w in (cel, num, txt, pie):
                    w.bind("<Button-1>", lambda _, ff=f, cc=c: self.click_dia(ff, cc))
                    w.bind("<Double-1>", lambda _, ff=f, cc=c: self.doble_dia(ff, cc))
                fila.append({"frame": cel, "num": num, "txt": txt, "pie": pie, "fecha": None})
            self.celdas.append(fila)

        # ----- detalle del dia -----
        det = tk.Frame(cuerpo, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1,
                       width=420)
        det.grid(row=0, column=1, sticky="ns", padx=(10, 0))
        det.grid_propagate(False)
        det.pack_propagate(False)
        self.lbl_dia = tk.Label(det, text="Elegi un dia", bg=S.GRIS, fg=S.AZUL_OSC,
                                font=("Segoe UI", 12, "bold"), anchor="w", justify="left")
        self.lbl_dia.pack(fill="x", padx=10, pady=(10, 0))
        self.lbl_dia_tot = tk.Label(det, text="", bg=S.GRIS, fg=S.TXT_SUAVE,
                                    font=("Segoe UI", 9), anchor="w", justify="left")
        self.lbl_dia_tot.pack(fill="x", padx=10, pady=(0, 8))
        cols = ("Condado", "Hora", "Props", "Oferta", "V/O")
        fr = tk.Frame(det, bg=S.GRIS)
        fr.pack(fill="both", expand=True, padx=10)
        self.tv = ttk.Treeview(fr, columns=cols, show="headings", selectmode="browse")
        for c, w, anc in (("Condado", 120, "w"), ("Hora", 70, "w"), ("Props", 50, "e"),
                          ("Oferta", 85, "e"), ("V/O", 55, "e")):
            self.tv.heading(c, text=c)
            self.tv.column(c, width=w, anchor=anc, stretch=c == "Condado")
        self.tv.tag_configure("par", background=S.FILA_PAR)
        self.tv.tag_configure("impar", background=S.FILA_IMPAR)
        self.tv.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", self._doble_condado)
        ttk.Button(det, text="Ver todas las propiedades de este dia", style="Azul.TButton",
                   command=self.ver_dia).pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(det, text="Doble clic en un condado para ver solo sus propiedades.\n"
                           "Doble clic en un dia del calendario abre todo ese dia.",
                 bg=S.GRIS, fg=S.TXT_SUAVE, font=("Segoe UI", 8), justify="left").pack(
            anchor="w", padx=10, pady=(0, 10))
        self.lista_dia = []

    # ==================== datos ====================
    def _filas(self):
        filas = self.props.mostrados if self.v_solo_vista.get() else self.props.todas
        est = self.v_estado.get()
        return [r for r in filas if est == TODOS or r.get("Estado") == est]

    def refrescar(self):
        estados = sorted({r.get("Estado", "") for r in self.props.todas})
        self.cb_estado["values"] = [TODOS] + estados
        self.dias = A.por_dia(self._filas())
        if self._auto_mes and self.dias:
            self._auto_mes = False
            self.ir_proxima(dibujar=False)
        self.dibujar()

    def reiniciar(self):
        """Nueva busqueda: vuelve a saltar al primer mes con subastas."""
        self._auto_mes = True
        self.elegido = None

    def mover(self, delta):
        m = self.mes.month - 1 + delta
        self.mes = date(self.mes.year + m // 12, m % 12 + 1, 1)
        self.dibujar()

    def ir_hoy(self):
        self.mes = date.today().replace(day=1)
        self.elegir(date.today())

    def ir_proxima(self, dibujar=True):
        futuras = sorted(f for f in self.dias if f >= date.today())
        if not futuras:
            return
        self.mes = futuras[0].replace(day=1)
        self.elegido = futuras[0]
        if dibujar:
            self.dibujar()

    # ==================== dibujo ====================
    def dibujar(self):
        self.lbl_mes.config(text=f"{MESES[self.mes.month - 1]} {self.mes.year}")
        semanas = calendar.Calendar(firstweekday=6).monthdatescalendar(self.mes.year, self.mes.month)
        while len(semanas) < 6:
            ultimo = semanas[-1][-1]
            semanas.append([date.fromordinal(ultimo.toordinal() + i) for i in range(1, 8)])
        hoy = date.today()
        props_mes = subastas_mes = 0
        oferta_mes = 0.0
        for f, semana in enumerate(semanas[:6]):
            for c, dia in enumerate(semana):
                cel = self.celdas[f][c]
                cel["fecha"] = dia
                lista = self.dias.get(dia, [])
                del_mes = dia.month == self.mes.month
                props = sum(a["Props"] for a in lista)
                oferta = sum(a["Oferta total"] for a in lista)
                if del_mes:
                    props_mes += props
                    subastas_mes += len(lista)
                    oferta_mes += oferta
                bg = _color(props) if del_mes else S.GRIS
                borde = (S.AZUL if dia == self.elegido else
                         "#F9A825" if dia == hoy else bg)
                cel["frame"].config(bg=bg, highlightbackground=borde, highlightcolor=borde)
                cel["num"].config(text=str(dia.day), bg=bg,
                                  fg=(S.AZUL_OSC if del_mes else "#A7B4C4"))
                cabe = len(lista) if len(lista) <= self.lineas else max(1, self.lineas - 1)
                lineas = [f'{A.nombre_corto(a["Condado"])}  {_hora(a["Hora"])}  · {a["Props"]}'
                          for a in lista[:cabe]]
                if len(lista) > cabe:
                    lineas.append(f"+{len(lista) - cabe} condados mas")
                cel["txt"].config(text="\n".join(lineas), bg=bg,
                                  fg=S.TXT if del_mes else "#A7B4C4")
                cel["pie"].config(text=(f"{props} props · {A.fmt_dinero(oferta)}" if props else ""),
                                  bg=bg, fg=S.AZUL_OSC if del_mes else "#A7B4C4")
        self.lbl_mes_tot.config(
            text=(f"{subastas_mes} subastas · {props_mes:,} propiedades · "
                  f"oferta total {A.fmt_dinero(oferta_mes)}") if props_mes else "Sin subastas este mes")
        self._detalle()

    def _detalle(self):
        self.tv.delete(*self.tv.get_children())
        self.lista_dia = self.dias.get(self.elegido, []) if self.elegido else []
        if not self.elegido:
            self.lbl_dia.config(text="Elegi un dia")
            self.lbl_dia_tot.config(text="")
            return
        nombre = f"{DIAS[(self.elegido.weekday() + 1) % 7]} {self.elegido:%m/%d/%Y}"
        dias = (self.elegido - date.today()).days
        self.lbl_dia.config(text=nombre)
        props = sum(a["Props"] for a in self.lista_dia)
        if self.lista_dia:
            self.lbl_dia_tot.config(
                text=f"{len(self.lista_dia)} condados · {props} propiedades · "
                     f"{A.fmt_dinero(sum(a['Oferta total'] for a in self.lista_dia))}\n"
                     f"{'hoy' if dias == 0 else f'en {dias} dias' if dias > 0 else 'ya paso'}")
        else:
            self.lbl_dia_tot.config(text="Sin subastas este dia")
        for i, a in enumerate(self.lista_dia):
            self.tv.insert("", "end", iid=str(i), tags=("par" if i % 2 == 0 else "impar",),
                           values=(A.nombre_corto(a["Condado"]), _hora(a["Hora"]), a["Props"],
                                   A.fmt_dinero(a["Oferta total"]),
                                   f'{a["Mejor V/O"]:.1f}x' if a["Mejor V/O"] is not None else ""))

    def _al_redimensionar(self, ev):
        alto_celda = (ev.height - 30) / 6
        lineas = max(2, int((alto_celda - 44) // ALTO_LINEA))
        if lineas != self.lineas:
            self.lineas = lineas
            if self._redibujo:
                self.after_cancel(self._redibujo)
            self._redibujo = self.after(120, self.dibujar)

    # ==================== interaccion ====================
    def elegir(self, dia):
        self.elegido = dia
        if dia.month != self.mes.month or dia.year != self.mes.year:
            self.mes = dia.replace(day=1)
        self.dibujar()

    def click_dia(self, f, c):
        self.elegir(self.celdas[f][c]["fecha"])

    def doble_dia(self, f, c):
        self.elegir(self.celdas[f][c]["fecha"])
        self.ver_dia()

    def ver_dia(self):
        if self.elegido and self.lista_dia:
            est = self.v_estado.get()
            self.props.filtrar_fecha(self.elegido, estado=None if est == TODOS else est)
            self.ir_a_propiedades()

    def _doble_condado(self, _):
        sel = self.tv.selection()
        if sel:
            a = self.lista_dia[int(sel[0])]
            self.props.filtrar_fecha(self.elegido, a["Estado"], a["Condado"])
            self.ir_a_propiedades()
