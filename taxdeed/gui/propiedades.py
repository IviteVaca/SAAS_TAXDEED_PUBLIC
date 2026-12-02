"""Pestana Propiedades: filtros, vistas rapidas, tabla ordenable, ficha y favoritas."""
import io
import threading
import webbrowser
from datetime import datetime
from urllib.parse import quote_plus
import tkinter as tk
from tkinter import ttk, messagebox

import requests
from PIL import Image, ImageTk

from .. import analisis as A, favoritas, storage, config, fema, db, mapa, ficha as ficha_mod, fotos

from ..control import Control
from . import styles as S

COLS = ("Fav", "Rev", A.COL_ESTATUS, "Estado", "Condado", "Fecha", A.COL_DIAS, "Opening Bid", "Assessed Value",
        A.COL_RATIO, A.COL_MARGEN, A.COL_DECISION, A.COL_TIPO, A.COL_RIESGO, "Parcel ID",
        "Property Address", "Case Number")
ANCHOS = {"Fav": 34, "Rev": 34, A.COL_ESTATUS: 90, "Estado": 60, "Condado": 140, "Fecha": 86, A.COL_DIAS: 46,
          "Opening Bid": 92, "Assessed Value": 104, A.COL_RATIO: 98,
          A.COL_MARGEN: 96, A.COL_DECISION: 84, A.COL_TIPO: 110, A.COL_RIESGO: 150,
          "Parcel ID": 125, "Property Address": 230, "Case Number": 100}
DERECHA = {A.COL_DIAS, "Opening Bid", "Assessed Value", A.COL_RATIO, A.COL_MARGEN}
TODOS = "(todos)"
BUENA = 3.0          # Assessed / Oferta desde el cual la fila se pinta verde


class PanelPropiedades(tk.Frame):
    def __init__(self, parent, al_cambiar=None):
        super().__init__(parent, bg=S.BLANCO)
        self.todas, self.mostrados = [], []
        self.favs = favoritas.cargar()
        self.orden = None                  # (columna, desc) elegido con clic en encabezado
        self.sel_clave = None
        self._pendiente = None
        self._img_sat = None               # referencia a la PhotoImage satelital
        self.al_cambiar = al_cambiar       # avisa a la app (p.ej. para el resumen)
        self._ui()

    # ==================== UI ====================
    def _ui(self):
        f = tk.Frame(self, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1)
        f.pack(fill="x")
        fila1 = tk.Frame(f, bg=S.GRIS)
        fila1.pack(fill="x", padx=10, pady=(8, 4))
        fila2 = tk.Frame(f, bg=S.GRIS)
        fila2.pack(fill="x", padx=10, pady=(0, 8))

        self.v_vista = tk.StringVar(value=next(iter(A.VISTAS)))
        self.v_texto = tk.StringVar()
        self.v_estado = tk.StringVar(value=TODOS)
        self.v_condado = tk.StringVar(value=TODOS)
        self.v_bid_min, self.v_bid_max = tk.StringVar(), tk.StringVar()
        self.v_ass_min, self.v_ratio_min = tk.StringVar(), tk.StringVar()
        self.v_f_desde, self.v_f_hasta = tk.StringVar(), tk.StringVar()

        def etiqueta(p, txt, pad=(0, 4)):
            tk.Label(p, text=txt, bg=S.GRIS, fg=S.AZUL_OSC,
                     font=("Segoe UI", 9, "bold")).pack(side="left", padx=pad)

        etiqueta(fila1, "Vista rapida:")
        cb = ttk.Combobox(fila1, textvariable=self.v_vista, values=list(A.VISTAS),
                          state="readonly", width=40)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda _: self.aplicar())
        etiqueta(fila1, "Buscar:", (14, 4))
        e = ttk.Entry(fila1, textvariable=self.v_texto, width=22)
        e.pack(side="left")
        e.bind("<KeyRelease>", lambda _: self.aplicar_luego())
        etiqueta(fila1, "Estado:", (14, 4))
        self.cb_estado = ttk.Combobox(fila1, textvariable=self.v_estado, values=[TODOS],
                                      state="readonly", width=7)
        self.cb_estado.pack(side="left")
        self.cb_estado.bind("<<ComboboxSelected>>", lambda _: self._cambio_estado())
        etiqueta(fila1, "Condado:", (14, 4))
        self.cb_condado = ttk.Combobox(fila1, textvariable=self.v_condado, values=[TODOS],
                                       state="readonly", width=22)
        self.cb_condado.pack(side="left")
        self.cb_condado.bind("<<ComboboxSelected>>", lambda _: self.aplicar())

        for txt, var, ancho, pad in (("Oferta min $", self.v_bid_min, 9, (0, 4)),
                                     ("max $", self.v_bid_max, 9, (8, 4)),
                                     ("Assessed min $", self.v_ass_min, 9, (14, 4)),
                                     ("Valor/Oferta min", self.v_ratio_min, 5, (14, 4)),
                                     ("Subasta desde", self.v_f_desde, 11, (14, 4)),
                                     ("hasta", self.v_f_hasta, 11, (8, 4))):
            etiqueta(fila2, txt, pad)
            en = ttk.Entry(fila2, textvariable=var, width=ancho)
            en.pack(side="left")
            en.bind("<KeyRelease>", lambda _: self.aplicar_luego())
        tk.Label(fila2, text="(mm/dd/yyyy)", bg=S.GRIS, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 8)).pack(side="left", padx=4)
        ttk.Button(fila2, text="Limpiar filtros", style="Sec.TButton",
                   command=self.limpiar).pack(side="right")

        # ----- FEMA: riesgo de inundacion + regla de decision -----
        fb = tk.Frame(self, bg=S.AZUL_CLARO, highlightbackground=S.BORDE, highlightthickness=1)
        fb.pack(fill="x", pady=(8, 0))
        tk.Label(fb, text="INUNDACION (FEMA)", bg=S.AZUL_CLARO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(10, 8), pady=6)
        self.btn_fema = ttk.Button(fb, text="Analizar lo que se ve", style="Azul.TButton",
                                   command=self.analizar_fema)
        self.btn_fema.pack(side="left", pady=4)
        tk.Label(fb, text="En riesgo alto/moderado sirve solo si la oferta esta al menos",
                 bg=S.AZUL_CLARO, fg=S.TXT, font=("Segoe UI", 9)).pack(side="left", padx=(14, 4))
        self.v_margen = tk.StringVar(value=str(config.MARGEN_MIN_RIESGO))
        em = ttk.Entry(fb, textvariable=self.v_margen, width=4, justify="right")
        em.pack(side="left")
        em.bind("<KeyRelease>", lambda _: self._cambio_margen())
        tk.Label(fb, text="% bajo el Assessed", bg=S.AZUL_CLARO, fg=S.TXT,
                 font=("Segoe UI", 9)).pack(side="left", padx=(4, 0))
        self.lbl_fema = tk.Label(fb, text="", bg=S.AZUL_CLARO, fg=S.TXT_SUAVE,
                                 font=("Segoe UI", 9))
        self.lbl_fema.pack(side="right", padx=10)
        self._ctrl_fema = None

        # ----- barra de totales + acciones -----
        acc = tk.Frame(self, bg=S.BLANCO)
        acc.pack(fill="x", pady=(8, 6))
        self.lbl_tot = tk.Label(acc, text="Sin resultados todavia", bg=S.BLANCO, fg=S.AZUL_OSC,
                                font=("Segoe UI", 9, "bold"), anchor="w")
        self.lbl_tot.pack(side="left")
        self.lbl_mapa = tk.Label(acc, text="", bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 9))
        self.lbl_mapa.pack(side="left", padx=12)
        self.btn_ficha = ttk.Button(acc, text="Crear ficha", style="Azul.TButton",
                                    command=self.crear_ficha)
        self.btn_ficha.pack(side="right", padx=(6, 0))
        self.btn_mapa = ttk.Button(acc, text="Ver en el mapa", style="Azul.TButton",
                                   command=self.ver_mapa_todo)
        self.btn_mapa.pack(side="right", padx=(6, 0))
        for txt, cmd in (("Abrir mapa guardado", self.abrir_mapa_guardado),
                         ("Ya la revise", self.toggle_visto),
                         ("Exportar vista a Excel", self.exportar),
                         ("Google Maps", self.ver_mapa),
                         ("Abrir en el sitio", self.abrir_url),
                         ("Favorita", self.toggle_fav)):
            ttk.Button(acc, text=txt, style="Sec.TButton", command=cmd).pack(side="right", padx=(6, 0))

        # ----- tabla + ficha -----
        pan = ttk.PanedWindow(self, orient="horizontal")
        pan.pack(fill="both", expand=True)
        izq = tk.Frame(pan, bg=S.BLANCO)
        self.tree = ttk.Treeview(izq, columns=COLS, show="headings", selectmode="extended")
        for c in COLS:
            self.tree.heading(c, text={"Fav": "★", "Rev": "✓"}.get(c, c),
                              command=lambda col=c: self.ordenar(col))
            self.tree.column(c, width=ANCHOS[c], anchor="e" if c in DERECHA else "w",
                             stretch=c == "Property Address")
        self.tree.tag_configure("par", background=S.FILA_PAR)
        self.tree.tag_configure("impar", background=S.FILA_IMPAR)
        self.tree.tag_configure("buena", background="#E3F4E8")
        self.tree.tag_configure("fav", background="#FFF6D6")
        self.tree.tag_configure("descartada", background="#FBE3E3", foreground="#8A1C1C")
        self.tree.tag_configure("inactiva", background="#EDEFF2", foreground="#7A8594")
        self.tree.tag_configure("visto", background="#F1F3F6", foreground="#98A2B0")
        sbv = ttk.Scrollbar(izq, orient="vertical", command=self.tree.yview)
        sbh = ttk.Scrollbar(izq, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sbv.set, xscrollcommand=sbh.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sbv.grid(row=0, column=1, sticky="ns")
        sbh.grid(row=1, column=0, sticky="ew")
        izq.rowconfigure(0, weight=1)
        izq.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.mostrar_ficha())
        self.tree.bind("<Double-1>", lambda _: self.abrir_url())
        self.tree.bind("<Button-3>", self._menu_contextual)
        pan.add(izq, weight=4)

        der = tk.Frame(pan, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1)
        tk.Label(der, text="FICHA DE LA PROPIEDAD", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
        self.ficha = tk.Text(der, wrap="word", width=38, relief="flat", bg=S.GRIS,
                             fg=S.TXT, font=("Segoe UI", 9), padx=10, pady=4, cursor="arrow")
        self.ficha.tag_configure("lab", foreground=S.TXT_SUAVE, font=("Segoe UI", 8, "bold"))
        self.ficha.tag_configure("val", font=("Segoe UI", 10))
        self.ficha.tag_configure("big", foreground=S.AZUL_OSC, font=("Segoe UI", 12, "bold"))
        self.ficha.tag_configure("sec", foreground=S.AZUL_OSC, font=("Segoe UI", 9, "bold"))
        self.ficha.tag_configure("alerta", foreground="#A11B1B", font=("Segoe UI", 9, "bold"))
        self.ficha.pack(fill="both", expand=True)
        self._escribir_ficha(None)
        pan.add(der, weight=1)

        tk.Label(self, text="Verde: Assessed al menos 3 veces la oferta  |  Rojo: descartada por FEMA  |  "
                            "Amarillo: favorita  |  Gris: ya revisada  |  "
                            "Doble clic abre la propiedad  |  Clic derecho: mas opciones  |  "
                            "Clic en el encabezado ordena",
                 bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))

        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Abrir en el sitio", command=self.abrir_url)
        self.menu.add_command(label="Ver en Google Maps", command=self.ver_mapa)
        self.menu.add_command(label="Marcar / quitar favorita", command=self.toggle_fav)
        self.menu.add_command(label="Marcar / quitar 'ya la revise'", command=self.toggle_visto)
        self.menu.add_command(label="Crear ficha para el cliente", command=self.crear_ficha)
        self.menu.add_separator()
        self.menu.add_command(label="Copiar Parcel ID", command=lambda: self._copiar("Parcel ID"))
        self.menu.add_command(label="Copiar direccion", command=lambda: self._copiar("Property Address"))
        self.menu.add_command(label="Copiar Case Number", command=lambda: self._copiar("Case Number"))
        self.menu.add_command(label="Solo este condado", command=self._solo_condado)

    # ==================== datos ====================
    def set_datos(self, filas):
        self.todas = []
        self.agregar(filas, inmediato=True)

    def agregar(self, filas, inmediato=False):
        fema.usar_cache(filas)                    # lo ya analizado aparece al instante
        margen = self._margen()
        for r in filas:
            A.enriquecer(r)
            A.enriquecer_fema(r, margen)
            r["_fav"] = A.clave(r) in self.favs
        self.todas.extend(filas)
        self._actualizar_combos()
        if inmediato:
            self.aplicar()
        else:
            self.aplicar_luego(900)

    def fusionar(self, filas):
        """Reemplaza las propiedades que ya estan (misma clave) y agrega las nuevas.
        Lo usa 'Revisar actualizaciones' para refrescar el estado sin borrar lo demas."""
        indice = {A.clave(r): i for i, r in enumerate(self.todas)}
        nuevas = []
        fema.usar_cache(filas)
        margen = self._margen()
        for r in filas:
            A.enriquecer(r)
            A.enriquecer_fema(r, margen)
            r["_fav"] = A.clave(r) in self.favs
            i = indice.get(A.clave(r))
            if i is None:
                nuevas.append(r)
            else:
                for k in ("_fema",):                    # no perder lo ya analizado
                    if k in self.todas[i] and k not in r:
                        r[k] = self.todas[i][k]
                self.todas[i] = r
        self.todas.extend(nuevas)
        self._actualizar_combos()
        self.aplicar_luego(300)

    def _actualizar_combos(self):
        estados = sorted({r.get("Estado", "") for r in self.todas})
        self.cb_estado["values"] = [TODOS] + estados
        est = self.v_estado.get()
        condados = sorted({r.get("Condado", "") for r in self.todas
                           if est == TODOS or r.get("Estado") == est})
        self.cb_condado["values"] = [TODOS] + condados

    def _cambio_estado(self):
        self.v_condado.set(TODOS)
        self._actualizar_combos()
        self.aplicar()

    # ==================== filtros ====================
    @staticmethod
    def _num(var):
        return A.dinero(var.get()) if var.get().strip() else None

    @staticmethod
    def _fecha(var):
        try:
            return datetime.strptime(var.get().strip(), "%m/%d/%Y").date()
        except ValueError:
            return None

    def criterios(self):
        return {"vista": self.v_vista.get(), "texto": self.v_texto.get(),
                "estado": None if self.v_estado.get() == TODOS else self.v_estado.get(),
                "condado": None if self.v_condado.get() == TODOS else self.v_condado.get(),
                "bid_min": self._num(self.v_bid_min), "bid_max": self._num(self.v_bid_max),
                "ass_min": self._num(self.v_ass_min), "ratio_min": self._num(self.v_ratio_min),
                "fecha_desde": self._fecha(self.v_f_desde), "fecha_hasta": self._fecha(self.v_f_hasta)}

    def descripcion(self):
        c = self.criterios()
        partes = [c["vista"]]
        for k, txt in (("estado", "Estado"), ("condado", "Condado"), ("texto", "Buscar"),
                       ("bid_min", "Oferta min"), ("bid_max", "Oferta max"),
                       ("ass_min", "Assessed min"), ("ratio_min", "V/O min"),
                       ("fecha_desde", "Desde"), ("fecha_hasta", "Hasta")):
            if c[k]:
                partes.append(f"{txt}: {c[k]}")
        return " | ".join(partes)

    def aplicar_luego(self, ms=350):
        if self._pendiente:
            self.after_cancel(self._pendiente)
        self._pendiente = self.after(ms, self.aplicar)

    def aplicar(self):
        self._pendiente = None
        filas = A.filtrar(self.todas, self.criterios())
        if self.orden:
            col, desc = self.orden
            filas = self._ordenadas(filas, col, desc)
        self.render(filas)
        if self.al_cambiar:
            self.al_cambiar()

    def limpiar(self):
        for v in (self.v_texto, self.v_bid_min, self.v_bid_max, self.v_ass_min,
                  self.v_ratio_min, self.v_f_desde, self.v_f_hasta):
            v.set("")
        self.v_estado.set(TODOS)
        self.v_condado.set(TODOS)
        self.v_vista.set(next(iter(A.VISTAS)))
        self.orden = None
        self._actualizar_combos()
        self.aplicar()

    def filtrar_condado(self, estado, condado, vista=None, limpiar=True):
        """Usado desde el Resumen: deja solo ese condado (y opcionalmente una vista)."""
        if limpiar:
            for v in (self.v_texto, self.v_bid_min, self.v_bid_max, self.v_ass_min,
                      self.v_ratio_min, self.v_f_desde, self.v_f_hasta):
                v.set("")
            self.v_vista.set(next(iter(A.VISTAS)))
        self.v_estado.set(estado or TODOS)
        self._actualizar_combos()
        self.v_condado.set(condado or TODOS)
        if vista:
            self.v_vista.set(vista)
        self.orden = None
        self.aplicar()

    def filtrar_fecha(self, fecha, estado=None, condado=None):
        """Usado desde el Calendario: un dia, opcionalmente un solo condado."""
        self.filtrar_condado(estado, condado)
        txt = fecha.strftime("%m/%d/%Y")
        self.v_f_desde.set(txt)
        self.v_f_hasta.set(txt)
        self.aplicar()

    def seleccionar(self, clave):
        for i, r in enumerate(self.mostrados):
            if A.clave(r) == clave:
                self.tree.selection_set(str(i))
                self.tree.see(str(i))
                return True
        return False

    # ==================== tabla ====================
    def _valores(self, r):
        vals = []
        for c in COLS:
            if c == "Fav":
                vals.append("★" if r.get("_fav") else "")
            elif c == "Rev":
                vals.append("✓" if r.get("_visto") else "")
            elif c == "Fecha":
                vals.append(r["_fecha"].strftime("%m/%d/%Y") if r.get("_fecha") else r.get("Fecha Subasta", ""))
            elif c in ("Opening Bid", "Assessed Value"):
                vals.append(A.fmt_dinero(A.dinero(r.get(c))))
            else:
                vals.append(r.get(c, ""))
        return vals

    def _tag(self, r, i):
        if r.get("_visto"):
            return "visto"
        if r.get("_estatus") not in (None, "", db.ACTIVA):
            return "inactiva"
        if r.get("_fav"):
            return "fav"
        if r.get("_decision") == A.DESCARTADA:
            return "descartada"
        if (r.get("_ratio") or 0) >= BUENA:
            return "buena"
        return "par" if i % 2 == 0 else "impar"

    def render(self, filas):
        self.tree.delete(*self.tree.get_children())
        self.mostrados = filas
        elegido = None
        for i, r in enumerate(filas):
            self.tree.insert("", "end", iid=str(i), values=self._valores(r), tags=(self._tag(r, i),))
            if self.sel_clave and A.clave(r) == self.sel_clave:
                elegido = str(i)
        if elegido:
            self.tree.selection_set(elegido)
        elif self.sel_clave:
            self._escribir_ficha(None)
        self._totales()

    def _totales(self):
        t = A.totales(self.mostrados)
        if not self.todas:
            self.lbl_tot.config(text="Sin resultados todavia")
            return
        txt = f"{len(self.mostrados):,} de {len(self.todas):,} propiedades"
        if self.mostrados:
            txt += (f"   |   Oferta total {A.fmt_dinero(t['oferta_total'])}"
                    f"   |   Promedio {A.fmt_dinero(t['oferta_prom'])}"
                    f"   |   Assessed > oferta: {t['assessed_mayor']:,}")
        self.lbl_tot.config(text=txt)

    def _ordenadas(self, filas, col, desc):
        con = [r for r in filas if not A.valor_orden(r, col)[0]]
        sin = [r for r in filas if A.valor_orden(r, col)[0]]
        return sorted(con, key=lambda r: A.valor_orden(r, col)[1], reverse=desc) + sin

    def ordenar(self, col):
        col_real = "Fecha Subasta" if col == "Fecha" else col
        desc = not (self.orden and self.orden[0] == col_real and self.orden[1])
        self.orden = (col_real, desc)
        for c in COLS:
            base = {"Fav": "★", "Rev": "✓"}.get(c, c)
            flecha = (" ▼" if desc else " ▲") if (c == col) else ""
            self.tree.heading(c, text=base + flecha)
        self.render(self._ordenadas(self.mostrados, col_real, desc))

    # ==================== fila seleccionada ====================
    def actual(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.mostrados[int(sel[0])]

    def seleccionadas(self):
        """Todas las filas marcadas en la tabla (se marcan con Ctrl o Shift)."""
        return [self.mostrados[int(i)] for i in self.tree.selection()]

    def _refrescar_filas(self, filas):
        """Vuelve a pintar solo esas filas (sin rearmar la tabla)."""
        indice = {id(r): i for i, r in enumerate(self.mostrados)}
        for r in filas:
            i = indice.get(id(r))
            if i is not None:
                self.tree.item(str(i), values=self._valores(r), tags=(self._tag(r, i),))

    def mostrar_ficha(self):
        r = self.actual()
        self.sel_clave = A.clave(r) if r else None
        self._escribir_ficha(r)

    def _escribir_ficha(self, r):
        t = self.ficha
        t.config(state="normal")
        t.delete("1.0", "end")
        self._img_sat = None
        if not r:
            t.insert("end", "Selecciona una propiedad para ver todos sus datos.", "lab")
            t.config(state="disabled")
            return
        t.insert("end", f'{r.get("Property Address") or "(sin direccion)"}\n', "big")
        t.insert("end", f'{r.get("Condado", "")}, {r.get("Estado", "")}\n\n', "lab")
        self._insertar_satelital(r)
        clasif = r.get("_clasif", {})
        clasif_lineas = []
        if clasif.get("tipo"):
            clasif_lineas.append(clasif["tipo"])
        if clasif.get("lotes", 1) > 1:
            clasif_lineas.append(f"{clasif['lotes']} lotes")
        if clasif.get("acres"):
            clasif_lineas.append(f"{clasif['acres']:.2f} acres")
        if clasif.get("sqft"):
            clasif_lineas.append(f"{clasif['sqft']:,} sqft")
        if clasif.get("dimensiones"):
            clasif_lineas.append(clasif["dimensiones"])
        if clasif.get("subdivision"):
            clasif_lineas.append(clasif["subdivision"])
        if clasif.get("bloque"):
            clasif_lineas.append(f"Bloque {clasif['bloque']}")
        if clasif.get("seccion"):
            clasif_lineas.append(f"Seccion {clasif['seccion']}")
        if clasif.get("interes"):
            clasif_lineas.append(f"{clasif['interes']*100:.0f}% interes (multi-dueno)")
        elif clasif.get("multi_dueno"):
            clasif_lineas.append("Multi-dueno")
        tipo_txt = " | ".join(clasif_lineas) if clasif_lineas else "Sin datos"

        filas = [("TIPO DE PROPIEDAD", tipo_txt),
                 ("OPENING BID", A.fmt_dinero(r["_bid"])),
                 ("ASSESSED VALUE", A.fmt_dinero(r["_assessed"]) or "sin dato"),
                 ("VALOR / OFERTA", r.get(A.COL_RATIO) or "-"),
                 ("MARGEN (ASSESSED - OFERTA)", r.get(A.COL_MARGEN) or "-"),
                 ("SUBASTA", r.get("Hora Subasta") or r.get("Fecha Subasta", "")),
                 ("DIAS QUE FALTAN", r.get(A.COL_DIAS, "")),
                 ("ESTATUS DE LA SUBASTA", self._txt_estatus(r)),
                 ("RIESGO DE INUNDACION (FEMA)", self._txt_fema(r)),
                 ("DECISION", (r["_decision"] + ": " + r["_motivo"]) if r.get("_decision")
                  else "sin analizar con FEMA"),
                 ("CASE NUMBER", r.get("Case Number", "")),
                 ("CASE TYPE", r.get("Case Type", "")),
                 ("PARCEL ID", r.get("Parcel ID", "")),
                 ("CERTIFICATE NUMBER", r.get("Certificate Number", "")),
                 ("AID", r.get("AID", "")),
                 ("LEGAL DESCRIPTION", r.get("Legal Description", ""))]
        for lab, val in filas[:9]:
            t.insert("end", lab + "\n", "lab")
            t.insert("end", f"{val}\n\n", "val")
        for lab, val in filas[9:]:
            t.insert("end", lab + "\n", "lab")
            t.insert("end", f"{val}\n\n", "val")
        t.insert("end", "Assessed Value es el valor fiscal del condado, no el precio de mercado. "
                        "Revisar titulo, gravamenes y estado del inmueble antes de ofertar.", "lab")
        t.config(state="disabled")

    @staticmethod
    def _coord_de(r):
        """(lon, lat) de la propiedad, o None."""
        xy = r.get("_xy") or fema.coordenadas(r, buscar=True)
        if xy:
            return xy[0], xy[1]
        return None

    def _insertar_satelital(self, r):
        """Descarga la foto satelital de Esri y la muestra en la ficha (en hilo)."""
        coord = self._coord_de(r)
        if not coord:
            return
        lon, lat = coord
        clave = A.clave(r)
        t = self.ficha
        t.insert("end", "Cargando imagen satelital...\n\n", "lab")

        def descargar():
            try:
                url = fotos.url_aerea(lon, lat, ancho=380, alto=220, zoom=0.0006)
                resp = requests.get(url, timeout=15)
                if resp.status_code != 200 or len(resp.content) < 3_000:
                    return
                img = Image.open(io.BytesIO(resp.content))
                ancho_panel = min(t.winfo_width() - 30, 360)
                if ancho_panel < 100:
                    ancho_panel = 300
                ratio = ancho_panel / img.width
                img = img.resize((ancho_panel, int(img.height * ratio)), Image.LANCZOS)
            except Exception:
                return
            def mostrar():
                if self.sel_clave != clave:
                    return
                self._img_sat = ImageTk.PhotoImage(img)
                t.config(state="normal")
                try:
                    idx = t.search("Cargando imagen satelital...", "1.0")
                    if idx:
                        t.delete(idx, f"{idx} lineend +1c")
                        t.image_create(idx, image=self._img_sat)
                        t.insert(f"{idx} +1c", "\n\n")
                except tk.TclError:
                    pass
                t.config(state="disabled")
            t.after(0, mostrar)

        threading.Thread(target=descargar, daemon=True).start()

    @staticmethod
    def _txt_estatus(r):
        if not r.get("_estatus"):
            return "sin datos de la base"
        txt = r["_estatus"]
        if r.get("_estatus_detalle"):
            txt += " - " + r["_estatus_detalle"]
        if r.get("_ultima_vez"):
            txt += "\nVista en el sitio por ultima vez: " + r["_ultima_vez"].replace("T", " ")[:16]
        try:
            hist = db.historial(r.get("Condado"), r.get("AID"))
        except Exception:
            hist = []
        for h in hist[-6:]:
            txt += (f'\n  {h["cuando"].replace("T", " ")[:16]}  {h["campo"]}: '
                    f'{h["antes"] or "-"} -> {h["despues"]}')
        return txt

    @staticmethod
    def _txt_fema(r):
        f = r.get("_fema")
        if not f:
            return "sin analizar"
        txt = f.get("riesgo", "")
        if f.get("zona"):
            txt += " - zona " + f["zona"]
        if f.get("subtipo"):
            txt += " (" + f["subtipo"].lower() + ")"
        if f.get("bfe"):
            txt += " - nivel de inundacion base " + str(f["bfe"]) + " ft"
        return txt + "\nUbicacion: " + f.get("ubicacion", "")

    # ==================== FEMA ====================
    def _margen(self):
        try:
            return float(self.v_margen.get().replace("%", "").strip())
        except (ValueError, AttributeError):
            return config.MARGEN_MIN_RIESGO

    def _cambio_margen(self):
        margen = self._margen()
        for r in self.todas:
            A.enriquecer_fema(r, margen)
        self.aplicar_luego()

    def analizar_fema(self):
        if self._ctrl_fema:                        # ya corriendo -> Parar
            self._ctrl_fema.parar()
            self.btn_fema.config(text="Parando...", state="disabled")
            return
        pendientes = [r for r in self.mostrados if not r.get("_fema")]
        if not pendientes:
            messagebox.showinfo("FEMA", "Todas las propiedades que se ven ya estan analizadas.")
            return
        self._ctrl_fema = Control()
        self.btn_fema.config(text="Parar analisis")
        self.lbl_fema.config(text=f"Analizando 0 de {len(pendientes)}...")

        # el hilo solo escribe en `estado`; la ventana lo lee cada 300 ms
        # (tkinter no se puede tocar desde otro hilo)
        estado = {"n": 0, "total": len(pendientes), "fin": False, "error": None}

        def progreso(n, total):
            estado["n"] = n

        def trabajar():
            try:
                fema.consultar_varias(pendientes, progreso=progreso, control=self._ctrl_fema)
            except Exception as e:
                estado["error"] = str(e)
            estado["fin"] = True

        def vigilar():
            if estado["fin"]:
                self._fin_fema(pendientes, estado["error"])
                return
            self.lbl_fema.config(text=f"Analizando {estado['n']} de {estado['total']}...")
            self.after(300, vigilar)

        threading.Thread(target=trabajar, daemon=True).start()
        self.after(300, vigilar)

    def _fin_fema(self, pendientes, error):
        detenido = self._ctrl_fema.detenido
        self._ctrl_fema = None
        self.btn_fema.config(text="Analizar lo que se ve", state="normal")
        margen = self._margen()
        for r in pendientes:
            A.enriquecer_fema(r, margen)
        hechas = [r for r in pendientes if r.get("_fema")]
        cuenta = {}
        for r in hechas:
            cuenta[r["_decision"]] = cuenta.get(r["_decision"], 0) + 1
        txt = (f"{len(hechas)} analizadas{' (detenido)' if detenido else ''}: "
               f"{cuenta.get(A.SIRVE, 0)} sirven, {cuenta.get(A.REVISAR, 0)} a revisar, "
               f"{cuenta.get(A.DESCARTADA, 0)} descartadas")
        if error:
            txt += "  |  error: " + error[:60]
        self.lbl_fema.config(text=txt)
        self.aplicar()

    # ==================== mapa ====================
    def ver_mapa_todo(self):
        """Ubica lo que se ve y abre el mapa en el navegador."""
        filas = list(self.mostrados)
        if not filas:
            messagebox.showinfo("Mapa", "No hay propiedades en la vista.")
            return
        for r in filas:                                  # lo ya ubicado no se vuelve a buscar
            if "_xy" not in r:
                xy = fema.coordenadas(r, buscar=False)
                if xy:
                    r["_xy"] = xy
        faltan = [r for r in filas if "_xy" not in r]
        if faltan and len(faltan) > 300 and not messagebox.askyesno(
                "Mapa", f"Hay que buscar la ubicacion de {len(faltan)} direcciones "
                        f"(unos {len(faltan) * 0.1:.0f} segundos). Continuar?"):
            return
        self.btn_mapa.config(state="disabled")
        estado = {"n": 0, "total": len(faltan), "fin": False, "error": None}

        def trabajar():
            try:
                if faltan:
                    fema.ubicar_varias(faltan, progreso=lambda n, t: estado.update(n=n))
            except Exception as e:
                estado["error"] = str(e)
            estado["fin"] = True

        def vigilar():
            if not estado["fin"]:
                self.lbl_mapa.config(text=f"Ubicando {estado['n']} de {estado['total']}...")
                self.after(300, vigilar)
                return
            self.btn_mapa.config(state="normal")
            if estado["error"]:
                self.lbl_mapa.config(text="")
                messagebox.showerror("Mapa", estado["error"])
                return
            try:
                ruta, n = mapa.abrir(filas, titulo=self.descripcion()[:80])
            except Exception as e:
                messagebox.showerror("Mapa", str(e))
                return
            sin = len(filas) - n
            self.lbl_mapa.config(text=f"Mapa: {n} ubicadas" + (f", {sin} sin direccion" if sin else ""))

        threading.Thread(target=trabajar, daemon=True).start()
        self.after(100, vigilar)

    def abrir_url(self):
        r = self.actual()
        if r and r.get("URL"):
            webbrowser.open(r["URL"])

    def ver_mapa(self):
        r = self.actual()
        if r and r.get("Property Address"):
            webbrowser.open("https://www.google.com/maps/search/?api=1&query="
                            + quote_plus(r["Property Address"]))
        elif r:
            messagebox.showinfo("Mapa", "Esta propiedad no tiene direccion.")

    def toggle_fav(self):
        r = self.actual()
        if not r:
            return
        k = A.clave(r)
        r["_fav"] = not r.get("_fav")
        (self.favs.add if r["_fav"] else self.favs.discard)(k)
        try:
            favoritas.guardar(self.favs)
        except Exception as e:
            messagebox.showerror("Favoritas", f"No se pudo guardar: {e}")
        i = self.tree.selection()[0]
        self.tree.item(i, values=self._valores(r), tags=(self._tag(r, int(i)),))
        if self.al_cambiar:
            self.al_cambiar()

    def _copiar(self, campo):
        r = self.actual()
        if r:
            self.clipboard_clear()
            self.clipboard_append(str(r.get(campo, "")))

    def _solo_condado(self):
        r = self.actual()
        if r:
            self.filtrar_condado(r.get("Estado"), r.get("Condado"), limpiar=False)

    def _menu_contextual(self, ev):
        fila = self.tree.identify_row(ev.y)
        if fila:
            self.tree.selection_set(fila)
            self.menu.tk_popup(ev.x_root, ev.y_root)


    # ==================== ya revisadas ====================
    def toggle_visto(self):
        """Marca (o desmarca) lo seleccionado como 'ya lo revise'. Queda en la base,
        asi en la proxima busqueda no hay que volver a mirarlo."""
        filas = self.seleccionadas()
        if not filas:
            messagebox.showinfo("Ya la revise", "Marca primero una o varias propiedades "
                                                "en la tabla (Ctrl o Shift para varias).")
            return
        poner = not all(r.get("_visto") for r in filas)     # si hay alguna sin marcar, marca todas
        for r in filas:
            try:
                db.marcar_visto(r.get("Condado"), r.get("AID"), poner)
            except Exception as e:
                messagebox.showerror("Ya la revise", str(e))
                return
            r["_visto"] = poner
        self._refrescar_filas(filas)
        self.lbl_mapa.config(text=f'{len(filas)} {"marcadas como revisadas" if poner else "sin marcar"}')
        if self.al_cambiar:
            self.al_cambiar()

    def abrir_mapa_guardado(self):
        """Abre el ultimo mapa generado, sin volver a ubicar nada."""
        try:
            mapa.abrir_archivo()
        except FileNotFoundError:
            messagebox.showinfo("Mapa", 'Todavia no hay un mapa guardado. '
                                        'Usa "Ver en el mapa" una vez y queda guardado.')

    # ==================== ficha tecnica para el cliente ====================
    def crear_ficha(self):
        filas = self.seleccionadas()
        if not filas:
            if not messagebox.askyesno("Crear ficha",
                                       "No hay ninguna propiedad marcada.\n\n"
                                       f"Hacer la ficha con las {len(self.mostrados)} que se ven?"):
                return
            filas = list(self.mostrados)
        if not filas:
            return
        if len(filas) > 30 and not messagebox.askyesno(
                "Crear ficha", f"Son {len(filas)} propiedades y hay que bajar las fotos de cada "
                               f"una (unos {len(filas) * 2} segundos). Continuar?"):
            return
        opciones = _DialogoFicha(self, len(filas), self.descripcion()).resultado
        if not opciones:
            return
        self.btn_ficha.config(state="disabled")
        estado = {"n": 0, "total": len(filas), "fin": False, "error": None, "ruta": None, "fotos": 0}

        def trabajar():
            try:
                estado["ruta"], estado["fotos"] = ficha_mod.construir(
                    filas, titulo=opciones["titulo"],
                    mostrar_direccion=opciones["direccion"],
                    mostrar_fecha=opciones["fecha"],
                    progreso=lambda n, t: estado.update(n=n))
            except Exception as e:
                estado["error"] = str(e)
            estado["fin"] = True

        def vigilar():
            if not estado["fin"]:
                self.lbl_mapa.config(text=f"Armando la ficha: {estado['n']} de {estado['total']} "
                                          f"(bajando fotos)...")
                self.after(400, vigilar)
                return
            self.btn_ficha.config(state="normal")
            if estado["error"]:
                self.lbl_mapa.config(text="")
                messagebox.showerror("Crear ficha", estado["error"])
                return
            sin = estado["total"] - estado["fotos"]
            self.lbl_mapa.config(text=f'Ficha creada: {estado["total"]} propiedades'
                                      + (f", {sin} sin foto" if sin else ""))
            ficha_mod.abrir(estado["ruta"])

        threading.Thread(target=trabajar, daemon=True).start()
        self.after(200, vigilar)

    def exportar(self):
        if not self.mostrados:
            messagebox.showinfo("Exportar", "No hay propiedades en la vista.")
            return
        try:
            hoja = storage.exportar_vista(self.mostrados, self.descripcion())
            messagebox.showinfo("Exportado", f"{len(self.mostrados)} propiedades en la hoja "
                                             f"'{hoja}'\n{config.LIBRO}")
        except Exception as e:
            messagebox.showerror("Error", str(e))


class _DialogoFicha(tk.Toplevel):
    """Pregunta el titulo y que se muestra en la ficha del cliente."""

    def __init__(self, padre, cuantas, descripcion):
        super().__init__(padre)
        self.resultado = None
        self.title("Crear ficha para el cliente")
        self.configure(bg=S.GRIS)
        self.transient(padre.winfo_toplevel())
        self.resizable(False, False)
        cont = tk.Frame(self, bg=S.GRIS)
        cont.pack(padx=16, pady=14)
        tk.Label(cont, text=f"{cuantas} propiedad{'es' if cuantas != 1 else ''} en la ficha",
                 bg=S.GRIS, fg=S.AZUL_OSC, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(cont, text="La ficha solo muestra foto, ID, precio de inicio y assessed value.\n"
                            "No lleva nada interno (ni FEMA, ni decisiones, ni margenes).",
                 bg=S.GRIS, fg=S.TXT_SUAVE, font=("Segoe UI", 9), justify="left").pack(anchor="w",
                                                                                       pady=(2, 10))
        tk.Label(cont, text="TITULO", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w")
        self.v_titulo = tk.StringVar(value="Propiedades seleccionadas")
        e = ttk.Entry(cont, textvariable=self.v_titulo, width=44)
        e.pack(anchor="w", pady=(2, 10))
        self.v_dir = tk.BooleanVar(value=True)
        self.v_fecha = tk.BooleanVar(value=True)
        ttk.Checkbutton(cont, text="Mostrar la direccion", variable=self.v_dir).pack(anchor="w")
        ttk.Checkbutton(cont, text="Mostrar la fecha de la subasta",
                        variable=self.v_fecha).pack(anchor="w")
        fuentes = ["Foto aerea (gratis)"]
        if fotos.hay_streetview():
            fuentes.insert(0, "Street View")
        if fotos.hay_mapillary():
            fuentes.insert(0, "Mapillary")
        tk.Label(cont, text="Fotos disponibles: " + ", ".join(fuentes)
                            + ("" if fotos.hay_streetview() else
                               "\nPara la foto de la fachada hace falta una llave gratuita de "
                               "Google\nen " + config.STREETVIEW_KEY_FILE),
                 bg=S.GRIS, fg=S.TXT_SUAVE, font=("Segoe UI", 8), justify="left").pack(anchor="w",
                                                                                       pady=(10, 10))
        bot = tk.Frame(cont, bg=S.GRIS)
        bot.pack(fill="x")
        ttk.Button(bot, text="Crear", style="Azul.TButton", command=self._ok).pack(side="right")
        ttk.Button(bot, text="Cancelar", style="Sec.TButton",
                   command=self.destroy).pack(side="right", padx=(0, 6))
        e.focus_set()
        self.bind("<Return>", lambda _: self._ok())
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()
        self.wait_window()

    def _ok(self):
        self.resultado = {"titulo": self.v_titulo.get().strip() or "Propiedades seleccionadas",
                          "direccion": self.v_dir.get(), "fecha": self.v_fecha.get()}
        self.destroy()
