"""Pestana Sampling: due diligence manual de propiedades previo a subasta.

- Calificacion A+ a F
- Imagenes ilimitadas con Ctrl+V, clic para ampliar, carrusel con flechas
- Datos de la base separados y organizados al buscar por Parcel ID
"""
import io
import json
import tkinter as tk
from tkinter import ttk, messagebox

from PIL import Image, ImageTk, ImageGrab

from .. import sampling_db as sdb
from .. import sampling_pdf
from . import styles as S

TIPOS_PROPIEDAD = [
    "", "Residencial unifamiliar", "Residencial multifamiliar", "Townhouse / Condo",
    "Terreno vacante", "Comercial", "Industrial", "Mixto", "Agricola", "Otro",
]
TIPOS_GRAVAMEN = [
    "Impuestos atrasados", "Hipoteca", "HOA / Asociacion", "Juicio / Sentencia",
    "Gravamen mecanico", "Gravamen federal (IRS)", "Gravamen estatal",
    "Codigo de violaciones", "Otro",
]
OCUPACIONES = ["", "Vacante", "Ocupada por dueno", "Ocupada por inquilino", "Desconocido"]
ESTADOS_TITULO = ["", "Limpio", "Nublado", "Con gravamenes", "Desconocido"]
CONDICIONES = ["", "Excelente", "Buena", "Regular", "Mala", "Desconocido"]
DECISIONES = ["", "Comprar", "Pasar", "Investigar mas"]
CALIFICACIONES = ["", "A+", "A", "B", "C", "D", "F"]
THUMB_W, THUMB_H = 160, 110


class PanelSampling(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=S.BLANCO)
        self._imgs_tk = []
        self._imgs_bytes = []
        self._img_focus = -1
        self._id_actual = None
        self._grav_widgets = []
        self._datos_auto = None
        sdb.iniciar()
        self._ui()
        self._refrescar_lista()

    # ==================== UI ====================
    def _ui(self):
        pan = ttk.PanedWindow(self, orient="horizontal")
        pan.pack(fill="both", expand=True, padx=8, pady=8)

        # === PANEL IZQUIERDO: lista ===
        izq = tk.Frame(pan, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1)
        cab = tk.Frame(izq, bg=S.GRIS)
        cab.pack(fill="x", padx=8, pady=(8, 4))
        tk.Label(cab, text="REGISTROS DE SAMPLING", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Button(cab, text="+ Nuevo", style="Azul.TButton",
                   command=self._nuevo).pack(side="right")

        cols = ("parcel", "calif", "condado", "tipo", "decision", "fecha")
        f_tree = tk.Frame(izq, bg=S.GRIS)
        f_tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = ttk.Treeview(f_tree, columns=cols, show="headings", height=20,
                                 selectmode="browse")
        for c, txt, w in (("parcel", "Parcel ID", 120), ("calif", "Nota", 42),
                          ("condado", "Condado", 100), ("tipo", "Tipo", 90),
                          ("decision", "Decision", 80), ("fecha", "Modificado", 120)):
            self.tree.heading(c, text=txt)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure("par", background=S.FILA_PAR)
        self.tree.tag_configure("impar", background=S.FILA_IMPAR)
        sb = ttk.Scrollbar(f_tree, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._seleccionar())

        btns = tk.Frame(izq, bg=S.GRIS)
        btns.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btns, text="Eliminar seleccionado", style="Sec.TButton",
                   command=self._eliminar).pack(fill="x", pady=(0, 4))
        ttk.Button(btns, text="Exportar Lotes a PDF", style="Azul.TButton",
                   command=self._exportar_pdf).pack(fill="x")
        pan.add(izq, weight=1)

        # === PANEL DERECHO: formulario con scroll ===
        der_outer = tk.Frame(pan, bg=S.BLANCO)
        canvas = tk.Canvas(der_outer, bg=S.BLANCO, highlightthickness=0)
        vsb = ttk.Scrollbar(der_outer, orient="vertical", command=canvas.yview)
        self.form_frame = tk.Frame(canvas, bg=S.BLANCO)
        self._win_id = canvas.create_window((0, 0), window=self.form_frame, anchor="nw")
        self.form_frame.bind("<Configure>",
                             lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfigure(self._win_id, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def _scroll(e):
            canvas.yview_scroll(-1 * (e.delta // 120), "units")
        canvas.bind("<MouseWheel>", _scroll)
        self.form_frame.bind("<MouseWheel>", _scroll)
        self._canvas = canvas
        pan.add(der_outer, weight=3)

        f = self.form_frame
        f.columnconfigure(1, weight=1)

        # --- Identificacion ---
        self._seccion(f, "IDENTIFICACION", 0)
        row_id = tk.Frame(f, bg=S.BLANCO)
        row_id.grid(row=1, column=0, columnspan=3, padx=10, pady=3, sticky="ew")
        tk.Label(row_id, text="Parcel ID:", bg=S.BLANCO, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.e_parcel = ttk.Entry(row_id, width=28)
        self.e_parcel.pack(side="left", padx=(6, 6))
        ttk.Button(row_id, text="Buscar en base", style="Azul.TButton",
                   command=self._buscar_parcel).pack(side="left")
        tk.Label(row_id, text="  Calificacion:", bg=S.BLANCO, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 9, "bold")).pack(side="left", padx=(20, 0))
        self.e_calif = ttk.Combobox(row_id, values=CALIFICACIONES, width=5, state="readonly")
        self.e_calif.pack(side="left", padx=4)
        self.e_calif.set("")

        self.auto_frame = tk.Frame(f, bg=S.BLANCO)
        self.auto_frame.grid(row=2, column=0, columnspan=3, padx=10, pady=(2, 6), sticky="ew")
        self.lbl_auto_msg = tk.Label(self.auto_frame, text="", bg=S.BLANCO, fg=S.TXT_SUAVE,
                                     font=("Segoe UI", 9))
        self.lbl_auto_msg.pack(anchor="w")
        self._auto_labels = []

        # --- Imagenes ---
        self._seccion(f, "IMAGENES  (clic en + para agregar, Ctrl+V para pegar)", 3)
        self._img_container = tk.Frame(f, bg=S.BLANCO)
        self._img_container.grid(row=4, column=0, columnspan=3, padx=10, pady=6, sticky="ew")
        self._img_widgets = []
        self._crear_slot_agregar()
        tk.Label(f, text="Clic en imagen = ampliar  |  Clic derecho = borrar  |  Sin limite de imagenes",
                 bg=S.BLANCO, fg=S.TXT_SUAVE, font=("Segoe UI", 8)).grid(
            row=5, column=0, columnspan=3, padx=10, sticky="w")

        # --- Evaluacion manual ---
        self._seccion(f, "EVALUACION MANUAL", 6)
        r = 7
        self.e_tipo = self._combo(f, "Tipo de propiedad:", r, TIPOS_PROPIEDAD); r += 1
        self.e_valor_zona = self._entry(f, "Valor comercial de zona ($):", r); r += 1
        self.e_ocupacion = self._combo(f, "Ocupacion:", r, OCUPACIONES); r += 1
        self.e_condicion = self._combo(f, "Condicion:", r, CONDICIONES); r += 1
        self.e_zonificacion = self._entry(f, "Zonificacion:", r); r += 1
        self.e_ano = self._entry(f, "Ano de construccion:", r); r += 1
        self.e_lote = self._entry(f, "Tamano del lote:", r); r += 1
        self.e_estructura = self._entry(f, "Tamano estructura (sq ft):", r); r += 1
        self.e_hoa = self._entry(f, "HOA (no / monto mensual):", r); r += 1
        self.e_titulo = self._combo(f, "Estado del titulo:", r, ESTADOS_TITULO); r += 1
        self.e_ambiental = self._entry(f, "Problemas ambientales:", r); r += 1

        # --- Gravamenes ---
        self._seccion(f, "GRAVAMENES (LIENS)", r); r += 1
        self._grav_frame = tk.Frame(f, bg=S.BLANCO)
        self._grav_frame.grid(row=r, column=0, columnspan=3, padx=10, pady=4, sticky="ew"); r += 1
        ttk.Button(f, text="+ Agregar gravamen", style="Sec.TButton",
                   command=self._agregar_gravamen).grid(row=r, column=0, padx=10, pady=4, sticky="w"); r += 1

        # --- Analisis ---
        self._seccion(f, "ANALISIS Y DECISION", r); r += 1
        self.e_comps = self._text(f, "Ventas comparables:", r, h=3); r += 1
        self.e_notas = self._text(f, "Notas:", r, h=4); r += 1
        self.e_decision = self._combo(f, "Decision:", r, DECISIONES); r += 1
        self.e_oferta_max = self._entry(f, "Oferta maxima ($):", r); r += 1

        # --- Botones ---
        btn_f = tk.Frame(f, bg=S.BLANCO)
        btn_f.grid(row=r, column=0, columnspan=3, padx=10, pady=(12, 20), sticky="ew")
        ttk.Button(btn_f, text="GUARDAR", style="Azul.TButton",
                   command=self._guardar).pack(side="left", padx=(0, 8))
        ttk.Button(btn_f, text="Limpiar formulario", style="Sec.TButton",
                   command=self._limpiar_form).pack(side="left")

    # ---- helpers de UI ----
    def _seccion(self, parent, texto, row):
        tk.Label(parent, text=texto, bg=S.AZUL_CLARO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 10, "bold"), anchor="w", padx=10, pady=4).grid(
            row=row, column=0, columnspan=3, sticky="ew", padx=6, pady=(10, 4))

    def _entry(self, parent, label, row):
        tk.Label(parent, text=label, bg=S.BLANCO, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 9)).grid(row=row, column=0, padx=10, pady=3, sticky="w")
        e = ttk.Entry(parent, width=40)
        e.grid(row=row, column=1, columnspan=2, padx=(10, 20), pady=3, sticky="ew")
        return e

    def _combo(self, parent, label, row, values):
        tk.Label(parent, text=label, bg=S.BLANCO, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 9)).grid(row=row, column=0, padx=10, pady=3, sticky="w")
        c = ttk.Combobox(parent, values=values, width=37, state="readonly")
        c.grid(row=row, column=1, columnspan=2, padx=(10, 20), pady=3, sticky="ew")
        c.set(values[0] if values else "")
        return c

    def _text(self, parent, label, row, h=3):
        tk.Label(parent, text=label, bg=S.BLANCO, fg=S.TXT_SUAVE,
                 font=("Segoe UI", 9)).grid(row=row, column=0, padx=10, pady=3, sticky="nw")
        t = tk.Text(parent, width=50, height=h, wrap="word", font=("Segoe UI", 9),
                    relief="solid", bd=1, highlightbackground=S.BORDE)
        t.grid(row=row, column=1, columnspan=2, padx=(10, 20), pady=3, sticky="ew")
        return t

    # ==================== Imagenes ====================
    def _crear_slot_agregar(self):
        """Boton + al final de la galeria para agregar imagen."""
        self._btn_add_img = tk.Label(
            self._img_container, text="+\nCtrl+V", bg="#E8EEF6", fg=S.TXT_SUAVE,
            font=("Segoe UI", 11, "bold"), cursor="hand2",
            width=12, height=5, relief="groove", bd=1)
        self._btn_add_img.pack(side="left", padx=(0, 6), pady=4)
        self._btn_add_img.bind("<Button-1>", lambda e: self._focus_add())
        self._btn_add_img.bind("<Control-v>", lambda e: self._pegar_nueva())

    def _focus_add(self):
        self._img_focus = len(self._imgs_bytes)
        self._btn_add_img.focus_set()

    def _pegar_nueva(self):
        try:
            img = ImageGrab.grabclipboard()
            if img is None or not isinstance(img, Image.Image):
                return
        except Exception:
            return
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        blob = buf.getvalue()
        self._imgs_bytes.append(blob)
        self._agregar_thumbnail(img, len(self._imgs_bytes) - 1)

    def _agregar_thumbnail(self, img, idx):
        ratio = min(THUMB_W / img.width, THUMB_H / img.height)
        thumb = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
        tk_img = ImageTk.PhotoImage(thumb)
        self._imgs_tk.append(tk_img)

        fr = tk.Frame(self._img_container, bg=S.BORDE, highlightbackground=S.AZUL,
                      highlightthickness=0)
        lbl = tk.Label(fr, image=tk_img, bg="#E8EEF6", cursor="hand2")
        lbl.pack(padx=2, pady=2)
        lbl.bind("<Button-1>", lambda e, i=idx: self._ampliar(i))
        lbl.bind("<Button-3>", lambda e, i=idx: self._borrar_img(i))

        self._btn_add_img.pack_forget()
        fr.pack(side="left", padx=(0, 6), pady=4)
        self._btn_add_img.pack(side="left", padx=(0, 6), pady=4)
        self._img_widgets.append((fr, lbl))

    def _borrar_img(self, idx):
        if idx < 0 or idx >= len(self._imgs_bytes):
            return
        self._imgs_bytes.pop(idx)
        self._imgs_tk.pop(idx)
        fr, _ = self._img_widgets.pop(idx)
        fr.destroy()
        # re-bind indices
        for i, (_, lbl) in enumerate(self._img_widgets):
            lbl.bind("<Button-1>", lambda e, ii=i: self._ampliar(ii))
            lbl.bind("<Button-3>", lambda e, ii=i: self._borrar_img(ii))

    def _limpiar_imgs(self):
        for fr, _ in self._img_widgets:
            fr.destroy()
        self._img_widgets.clear()
        self._imgs_tk.clear()
        self._imgs_bytes.clear()

    # ---- Visor ampliado / carrusel ----
    def _ampliar(self, idx):
        if idx < 0 or idx >= len(self._imgs_bytes):
            return
        win = tk.Toplevel(self)
        win.title("Imagen ampliada")
        win.configure(bg="#1A1A1A")
        win.geometry("900x650")
        win.transient(self.winfo_toplevel())
        win.grab_set()

        state = {"idx": idx, "tk_img": None}

        top = tk.Frame(win, bg="#1A1A1A")
        top.pack(fill="x")
        lbl_titulo = tk.Label(top, text="", bg="#1A1A1A", fg="white",
                              font=("Segoe UI", 10, "bold"))
        lbl_titulo.pack(side="left", padx=12, pady=6)
        btn_x = tk.Label(top, text=" X ", bg="#C62828", fg="white",
                         font=("Segoe UI", 12, "bold"), cursor="hand2")
        btn_x.pack(side="right", padx=12, pady=6)
        btn_x.bind("<Button-1>", lambda e: win.destroy())

        lbl_img = tk.Label(win, bg="#1A1A1A")
        lbl_img.pack(fill="both", expand=True)

        nav = tk.Frame(win, bg="#1A1A1A")
        nav.pack(fill="x", pady=8)
        btn_prev = tk.Label(nav, text="  <  Anterior  ", bg=S.AZUL, fg="white",
                            font=("Segoe UI", 10, "bold"), cursor="hand2", padx=10, pady=4)
        btn_prev.pack(side="left", padx=20)
        lbl_counter = tk.Label(nav, text="", bg="#1A1A1A", fg="white",
                               font=("Segoe UI", 10))
        lbl_counter.pack(side="left", expand=True)
        btn_next = tk.Label(nav, text="  Siguiente  >  ", bg=S.AZUL, fg="white",
                            font=("Segoe UI", 10, "bold"), cursor="hand2", padx=10, pady=4)
        btn_next.pack(side="right", padx=20)

        def mostrar(i):
            if i < 0 or i >= len(self._imgs_bytes):
                return
            state["idx"] = i
            blob = self._imgs_bytes[i]
            img = Image.open(io.BytesIO(blob))
            max_w = max(win.winfo_width() - 40, 400)
            max_h = max(win.winfo_height() - 140, 300)
            ratio = min(max_w / img.width, max_h / img.height, 1.0)
            if ratio < 1.0:
                img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
            state["tk_img"] = ImageTk.PhotoImage(img)
            lbl_img.configure(image=state["tk_img"])
            lbl_titulo.configure(text=f"Imagen {i + 1} de {len(self._imgs_bytes)}")
            lbl_counter.configure(text=f"{i + 1} / {len(self._imgs_bytes)}")
            btn_prev.configure(bg=S.AZUL if i > 0 else "#555555")
            btn_next.configure(bg=S.AZUL if i < len(self._imgs_bytes) - 1 else "#555555")

        def prev(_=None):
            if state["idx"] > 0:
                mostrar(state["idx"] - 1)

        def nxt(_=None):
            if state["idx"] < len(self._imgs_bytes) - 1:
                mostrar(state["idx"] + 1)

        btn_prev.bind("<Button-1>", prev)
        btn_next.bind("<Button-1>", nxt)
        win.bind("<Left>", prev)
        win.bind("<Right>", nxt)
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Tab>", lambda e: win.destroy())

        win.update_idletasks()
        mostrar(idx)

    # ==================== Gravamenes ====================
    def _agregar_gravamen(self, tipo="", monto="", nota=""):
        row = tk.Frame(self._grav_frame, bg=S.BLANCO)
        row.pack(fill="x", pady=2)
        cb = ttk.Combobox(row, values=TIPOS_GRAVAMEN, width=22, state="readonly")
        cb.pack(side="left", padx=(0, 4))
        if tipo:
            cb.set(tipo)
        e_monto = ttk.Entry(row, width=12)
        e_monto.pack(side="left", padx=(0, 4))
        e_monto.insert(0, monto)
        tk.Label(row, text="$", bg=S.BLANCO, fg=S.TXT_SUAVE).pack(side="left")
        e_nota = ttk.Entry(row, width=25)
        e_nota.pack(side="left", padx=(4, 4))
        e_nota.insert(0, nota)
        gw = [cb, e_monto, e_nota, row]
        ttk.Button(row, text="X", width=2,
                   command=lambda: self._quitar_gravamen(gw)).pack(side="left")
        self._grav_widgets.append(gw)

    def _quitar_gravamen(self, gw):
        gw[3].destroy()
        if gw in self._grav_widgets:
            self._grav_widgets.remove(gw)

    def _leer_gravamenes(self):
        resultado = []
        for cb, e_monto, e_nota, _ in self._grav_widgets:
            t = cb.get().strip()
            m = e_monto.get().strip()
            n = e_nota.get().strip()
            if t or m or n:
                resultado.append({"tipo": t, "monto": m, "nota": n})
        return resultado

    def _limpiar_gravamenes(self):
        for _, _, _, row in self._grav_widgets:
            row.destroy()
        self._grav_widgets = []

    # ==================== Buscar propiedad (datos organizados) ====================
    def _buscar_parcel(self):
        parcel = self.e_parcel.get().strip()
        if not parcel:
            messagebox.showwarning("Sampling", "Escribe un Parcel ID.")
            return
        fila = sdb.buscar_por_parcel(parcel)
        if not fila:
            self._limpiar_auto()
            self.lbl_auto_msg.config(
                text="No se encontro en la base de datos. Puedes llenar los campos manualmente.",
                fg="#A11B1B")
            return
        datos = {}
        raw = fila.get("datos")
        if raw and isinstance(raw, str):
            try:
                datos = json.loads(raw)
            except Exception:
                pass
        self._datos_auto = fila
        self._mostrar_auto(fila, datos)

    def _mostrar_auto(self, fila, datos):
        self._limpiar_auto()
        self.lbl_auto_msg.config(text="Datos encontrados en la base:", fg=S.AZUL_OSC)
        campos = [
            ("Condado", fila.get("condado")),
            ("Estado", fila.get("estado")),
            ("Direccion", datos.get("Property Address")),
            ("Opening Bid", self._fmt_dinero(fila.get("opening_bid"))),
            ("Assessed Value", self._fmt_dinero(fila.get("assessed"))),
            ("Case Number", fila.get("case_number") or datos.get("Case Number")),
            ("Fecha subasta", fila.get("fecha_subasta")),
            ("Hora subasta", datos.get("Hora Subasta")),
            ("Estatus", fila.get("estatus")),
            ("Parcel ID", fila.get("parcel_id")),
            ("Tipo", datos.get("Case Type")),
            ("Descripcion legal", datos.get("Legal Description")),
        ]
        for lbl_txt, val in campos:
            if not val:
                continue
            row = tk.Frame(self.auto_frame, bg=S.BLANCO)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=f"{lbl_txt}:", bg=S.BLANCO, fg=S.AZUL_OSC,
                     font=("Segoe UI", 9, "bold"), width=18, anchor="e").pack(side="left")
            tk.Label(row, text=str(val), bg=S.BLANCO, fg=S.TXT,
                     font=("Segoe UI", 9), anchor="w").pack(side="left", padx=(6, 0))
            self._auto_labels.append(row)

    def _limpiar_auto(self):
        self.lbl_auto_msg.config(text="")
        for w in self._auto_labels:
            w.destroy()
        self._auto_labels.clear()

    @staticmethod
    def _fmt_dinero(v):
        if v is None:
            return None
        try:
            n = float(v)
            return f"${n:,.2f}"
        except (ValueError, TypeError):
            return str(v) if v else None

    # ==================== Lista ====================
    def _refrescar_lista(self, seleccionar_id=None):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(sdb.listar()):
            tag = "par" if i % 2 == 0 else "impar"
            iid = str(r["id"])
            self.tree.insert("", "end", iid=iid, values=(
                r.get("parcel_id") or "",
                r.get("calificacion") or "",
                r.get("condado") or "",
                r.get("tipo_propiedad") or "",
                r.get("decision") or "",
                (r.get("modificado") or "")[:16],
            ), tags=(tag,))
        if seleccionar_id and self.tree.exists(str(seleccionar_id)):
            self.tree.selection_set(str(seleccionar_id))
            self.tree.see(str(seleccionar_id))
        self.update_idletasks()

    def _seleccionar(self):
        sel = self.tree.selection()
        if not sel:
            return
        reg = sdb.cargar(int(sel[0]))
        if not reg:
            return
        self._cargar_form(reg)

    # ==================== Formulario ====================
    def _limpiar_form(self):
        self._id_actual = None
        self._datos_auto = None
        self.e_parcel.delete(0, "end")
        self.e_calif.set("")
        self._limpiar_auto()
        for e in (self.e_valor_zona, self.e_zonificacion, self.e_ano,
                  self.e_lote, self.e_estructura, self.e_hoa, self.e_ambiental,
                  self.e_oferta_max):
            e.delete(0, "end")
        for c in (self.e_tipo, self.e_ocupacion, self.e_condicion,
                  self.e_titulo, self.e_decision):
            c.set("")
        self.e_comps.delete("1.0", "end")
        self.e_notas.delete("1.0", "end")
        self._limpiar_imgs()
        self._limpiar_gravamenes()

    def _cargar_form(self, reg):
        self._limpiar_form()
        self._id_actual = reg.get("id")
        self._datos_auto = reg

        self.e_parcel.insert(0, reg.get("parcel_id") or "")
        self.e_calif.set(reg.get("calificacion") or "")

        datos_auto = reg.get("datos_auto") or ""
        if datos_auto:
            self.lbl_auto_msg.config(text=datos_auto[:300], fg=S.AZUL_OSC)

        self.e_tipo.set(reg.get("tipo_propiedad") or "")
        vz = reg.get("valor_zona")
        if vz is not None and vz != "" and str(vz) != "None":
            self.e_valor_zona.insert(0, str(vz))
        self.e_ocupacion.set(reg.get("ocupacion") or "")
        self.e_condicion.set(reg.get("condicion") or "")
        self.e_zonificacion.insert(0, reg.get("zonificacion") or "")
        self.e_ano.insert(0, reg.get("ano_construccion") or "")
        self.e_lote.insert(0, reg.get("tamano_lote") or "")
        self.e_estructura.insert(0, reg.get("tamano_estructura") or "")
        self.e_hoa.insert(0, reg.get("hoa") or "")
        self.e_titulo.set(reg.get("estado_titulo") or "")
        self.e_ambiental.insert(0, reg.get("problemas_ambientales") or "")
        self.e_comps.insert("1.0", reg.get("ventas_comparables") or "")
        self.e_notas.insert("1.0", reg.get("notas") or "")
        self.e_decision.set(reg.get("decision") or "")
        om = reg.get("oferta_maxima")
        if om is not None and om != "" and str(om) != "None":
            self.e_oferta_max.insert(0, str(om))

        try:
            gravs = json.loads(reg.get("gravamenes") or "[]")
        except Exception:
            gravs = []
        for g in gravs:
            self._agregar_gravamen(g.get("tipo", ""), g.get("monto", ""), g.get("nota", ""))

        for blob in reg.get("_imagenes") or []:
            if blob:
                try:
                    img = Image.open(io.BytesIO(blob))
                    self._imgs_bytes.append(blob)
                    self._agregar_thumbnail(img, len(self._imgs_bytes) - 1)
                except Exception:
                    pass

    def _guardar(self):
        parcel = self.e_parcel.get().strip()
        if not parcel:
            messagebox.showwarning("Sampling", "El Parcel ID es obligatorio.")
            return

        datos_auto_txt = self.lbl_auto_msg.cget("text")
        auto = self._datos_auto or {}

        valor_zona = None
        try:
            v = self.e_valor_zona.get().strip().replace(",", "").replace("$", "")
            if v:
                valor_zona = float(v)
        except ValueError:
            pass

        oferta_max = None
        try:
            v = self.e_oferta_max.get().strip().replace(",", "").replace("$", "")
            if v:
                oferta_max = float(v)
        except ValueError:
            pass

        direccion = ""
        raw_datos = auto.get("datos")
        if raw_datos and isinstance(raw_datos, str):
            try:
                direccion = json.loads(raw_datos).get("Property Address", "")
            except Exception:
                pass

        reg = {
            "id": self._id_actual,
            "parcel_id": parcel,
            "condado": auto.get("condado") or "",
            "estado": auto.get("estado") or "",
            "direccion": direccion,
            "datos_auto": datos_auto_txt,
            "tipo_propiedad": self.e_tipo.get(),
            "valor_zona": valor_zona,
            "gravamenes": json.dumps(self._leer_gravamenes(), ensure_ascii=False),
            "ocupacion": self.e_ocupacion.get(),
            "zonificacion": self.e_zonificacion.get().strip(),
            "ano_construccion": self.e_ano.get().strip(),
            "tamano_lote": self.e_lote.get().strip(),
            "tamano_estructura": self.e_estructura.get().strip(),
            "hoa": self.e_hoa.get().strip(),
            "estado_titulo": self.e_titulo.get(),
            "problemas_ambientales": self.e_ambiental.get().strip(),
            "condicion": self.e_condicion.get(),
            "ventas_comparables": self.e_comps.get("1.0", "end-1c").strip(),
            "notas": self.e_notas.get("1.0", "end-1c").strip(),
            "decision": self.e_decision.get(),
            "oferta_maxima": oferta_max,
            "calificacion": self.e_calif.get(),
        }

        try:
            new_id = sdb.guardar(reg, imagenes=list(self._imgs_bytes))
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo guardar: {e}")
            return
        self._id_actual = new_id
        self._refrescar_lista(seleccionar_id=new_id)
        messagebox.showinfo("Sampling", "Registro guardado.")

    def _nuevo(self):
        self._limpiar_form()
        self.e_parcel.focus_set()

    def _eliminar(self):
        sel = self.tree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Eliminar", "Seguro que quieres eliminar este registro?"):
            return
        sdb.eliminar(int(sel[0]))
        self._limpiar_form()
        self._refrescar_lista()

    def _exportar_pdf(self):
        from tkinter import filedialog
        ruta = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile="sampling_lotes.pdf",
            title="Guardar reporte de lotes",
        )
        if not ruta:
            return
        try:
            sampling_pdf.generar_pdf(ruta)
            messagebox.showinfo("PDF", f"Reporte generado:\n{ruta}")
            import os
            os.startfile(ruta)
        except ValueError as e:
            messagebox.showwarning("PDF", str(e))
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo generar el PDF:\n{e}")
