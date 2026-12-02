import queue
import threading
from datetime import datetime, date
import tkinter as tk
from tkinter import ttk, messagebox

from .. import config, scraper, storage, recursos, db
from ..sitios import cargar_sitios
from ..control import Control
from . import styles as S
from .propiedades import PanelPropiedades
from .resumen import PanelResumen
from .calendario import PanelCalendario
from .actualizaciones import VentanaActualizaciones
from .sampling import PanelSampling

try:
    from tkcalendar import DateEntry
    HAS_CAL = True
except Exception:
    HAS_CAL = False


class App:
    def __init__(self, root, sitios):
        self.root = root
        self.sitios = sitios
        self.estados = sorted({s["Estado"] for s in sitios})
        self.filtrados = list(sitios)
        self.resumenes = []
        self.desde = self.hasta = None
        self.cola = queue.Queue()
        self.control = None
        self.n_navegadores = config.N_NAVEGADORES
        self.reco = config.N_NAVEGADORES
        self._resumen_pend = None
        self.modo = "busqueda"

        root.title("TaxDeed Scraper")
        root.geometry("1360x820")
        root.minsize(1100, 680)
        try:
            root.state("zoomed")
        except tk.TclError:
            pass
        S.aplicar(root)
        self._ui()

    @property
    def resultados(self):
        return self.props.todas

    # ==================== UI ====================
    def _ui(self):
        # ---------- header + cuenta ----------
        head = tk.Frame(self.root, bg=S.AZUL)
        head.pack(fill="x")
        tk.Label(head, text="TaxDeed Scraper", bg=S.AZUL, fg=S.BLANCO,
                 font=("Segoe UI", 17, "bold")).pack(side="left", padx=(16, 8), pady=(12, 10))
        tk.Label(head, text="Buscador y analisis de subastas por condado", bg=S.AZUL,
                 fg="#CFE0F7", font=("Segoe UI", 10)).pack(side="left", pady=(17, 10))

        cuenta = tk.Frame(head, bg=S.AZUL)
        cuenta.pack(side="right", padx=16)
        tk.Label(cuenta, text="CUENTA REALAUCTION", bg=S.AZUL, fg="#CFE0F7",
                 font=("Segoe UI", 8, "bold")).grid(row=0, column=0, columnspan=5, sticky="w")
        self.v_usuario = tk.StringVar(value=config.USUARIO)
        self.v_password = tk.StringVar(value=config.PASSWORD)
        tk.Label(cuenta, text="Usuario", bg=S.AZUL, fg=S.BLANCO,
                 font=("Segoe UI", 9)).grid(row=1, column=0, padx=(0, 4))
        self.e_usuario = ttk.Entry(cuenta, textvariable=self.v_usuario, width=16)
        self.e_usuario.grid(row=1, column=1, pady=(0, 8))
        tk.Label(cuenta, text="Contrasena", bg=S.AZUL, fg=S.BLANCO,
                 font=("Segoe UI", 9)).grid(row=1, column=2, padx=(12, 4))
        self.e_password = ttk.Entry(cuenta, textvariable=self.v_password, width=16, show="•")
        self.e_password.grid(row=1, column=3, pady=(0, 8))
        self.v_ver_pass = tk.BooleanVar(value=False)
        ttk.Checkbutton(cuenta, text="ver", variable=self.v_ver_pass, style="Header.TCheckbutton",
                        command=lambda: self.e_password.config(
                            show="" if self.v_ver_pass.get() else "•")).grid(
            row=1, column=4, padx=(6, 0), pady=(0, 8))

        body = tk.Frame(self.root, bg=S.BLANCO)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # ---------- panel izquierdo ----------
        izq = tk.Frame(body, bg=S.GRIS, highlightbackground=S.BORDE, highlightthickness=1)
        izq.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        pad = tk.Frame(izq, bg=S.GRIS)
        pad.pack(fill="both", expand=True, padx=12, pady=12)

        tk.Label(pad, text="ESTADOS", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        self.lb_estados = tk.Listbox(
            pad, selectmode="extended", height=4, width=30, exportselection=False,
            bg=S.BLANCO, relief="flat", highlightthickness=1, highlightbackground=S.BORDE,
            selectbackground=S.AZUL, selectforeground=S.BLANCO, activestyle="none")
        for e in self.estados:
            self.lb_estados.insert("end", e)
        self.lb_estados.pack(fill="x", pady=(3, 0))
        self.lb_estados.bind("<<ListboxSelect>>", self.refrescar_condados)

        tk.Label(pad, text="BUSCAR CONDADO", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 0))
        self.buscar_var = tk.StringVar()
        eb = ttk.Entry(pad, textvariable=self.buscar_var, width=32)
        eb.pack(fill="x", pady=(3, 0))
        eb.bind("<KeyRelease>", self.refrescar_condados)

        cab = tk.Frame(pad, bg=S.GRIS)
        cab.pack(fill="x", pady=(10, 0))
        tk.Label(cab, text="CONDADOS", bg=S.GRIS, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.lbl_cond = tk.Label(cab, text="", bg=S.GRIS, fg=S.TXT_SUAVE,
                                 font=("Segoe UI", 8))
        self.lbl_cond.pack(side="right")

        fc = tk.Frame(pad, bg=S.GRIS)
        fc.pack(fill="both", expand=True, pady=(3, 0))
        sb = ttk.Scrollbar(fc, orient="vertical")
        self.lb_cond = tk.Listbox(
            fc, selectmode="extended", height=8, width=30, exportselection=False,
            bg=S.BLANCO, relief="flat", highlightthickness=1, highlightbackground=S.BORDE,
            selectbackground=S.AZUL, selectforeground=S.BLANCO, activestyle="none",
            yscrollcommand=sb.set)
        sb.config(command=self.lb_cond.yview)
        sb.pack(side="right", fill="y")
        self.lb_cond.pack(side="left", fill="both", expand=True)

        # ---------- opciones ----------
        opt = ttk.LabelFrame(pad, text="Opciones", padding=10)
        opt.pack(fill="x", pady=(10, 0))

        ttk.Label(opt, text="Desde:", background=S.GRIS).grid(row=0, column=0, sticky="w", pady=2)
        self.de_desde = (DateEntry(opt, date_pattern="mm/dd/yyyy", width=11)
                         if HAS_CAL else ttk.Entry(opt, width=12))
        if HAS_CAL:
            self.de_desde.set_date(date.today())
        else:
            self.de_desde.insert(0, date.today().strftime("%m/%d/%Y"))
        self.de_desde.grid(row=0, column=1, sticky="w", pady=2, padx=(6, 0))

        self.usar_hasta = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="Hasta:", variable=self.usar_hasta).grid(
            row=1, column=0, sticky="w", pady=2)
        self.de_hasta = (DateEntry(opt, date_pattern="mm/dd/yyyy", width=11)
                         if HAS_CAL else ttk.Entry(opt, width=12))
        if not HAS_CAL:
            self.de_hasta.insert(0, date.today().strftime("%m/%d/%Y"))
        self.de_hasta.grid(row=1, column=1, sticky="w", pady=2, padx=(6, 0))

        ttk.Label(opt, text="Navegadores:", background=S.GRIS).grid(
            row=2, column=0, sticky="w", pady=(8, 2))
        reco, _, _ = recursos.recomendados()
        self.n_nav = tk.IntVar(value=reco)
        self.sp_nav = ttk.Spinbox(opt, from_=1, to=config.MAX_NAVEGADORES, width=5,
                                  textvariable=self.n_nav, command=self.actualizar_reco)
        self.sp_nav.grid(row=2, column=1, sticky="w", pady=(8, 2), padx=(6, 0))
        self.sp_nav.bind("<KeyRelease>", lambda _: self.actualizar_reco())
        self.lbl_reco = tk.Label(opt, text="", bg=S.GRIS, fg=S.TXT_SUAVE, justify="left",
                                 font=("Segoe UI", 8), wraplength=190)
        self.lbl_reco.grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Button(opt, text="Usar recomendado", style="Sec.TButton",
                   command=self.usar_recomendado).grid(
            row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.v_incremental = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Solo bajar propiedades nuevas\n(las de la base no se repiten)",
                        variable=self.v_incremental).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.btn_iniciar = ttk.Button(pad, text="INICIAR BUSQUEDA", style="Azul.TButton",
                                      command=self.iniciar)
        self.btn_iniciar.pack(fill="x", pady=(10, 0))
        ctrl = tk.Frame(pad, bg=S.GRIS)
        ctrl.pack(fill="x", pady=(6, 0))
        ctrl.columnconfigure(0, weight=1)
        ctrl.columnconfigure(1, weight=1)
        self.btn_pausa = ttk.Button(ctrl, text="Pausar", style="Sec.TButton",
                                    command=self.pausar_reanudar, state="disabled")
        self.btn_pausa.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.btn_parar = ttk.Button(ctrl, text="Parar", style="Sec.TButton",
                                    command=self.parar, state="disabled")
        self.btn_parar.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        self.btn_descargar = ttk.Button(pad, text="Guardar todo en Excel", style="Sec.TButton",
                                        command=self.descargar, state="disabled")
        self.btn_descargar.pack(fill="x", pady=(6, 0))
        self.btn_abrir = ttk.Button(pad, text="Abrir busqueda guardada", style="Sec.TButton",
                                    command=self.abrir_guardada)
        self.btn_abrir.pack(fill="x", pady=(6, 0))
        base = tk.Frame(pad, bg=S.GRIS)
        base.pack(fill="x", pady=(6, 0))
        base.columnconfigure(0, weight=1)
        base.columnconfigure(1, weight=1)
        self.btn_actualizar = ttk.Button(base, text="Revisar actualizaciones", style="Sec.TButton",
                                         command=self.revisar_actualizaciones)
        self.btn_actualizar.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.btn_base = ttk.Button(base, text="Ver base de datos", style="Sec.TButton",
                                   command=self.cargar_base)
        self.btn_base.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        self.actualizar_reco(repetir=True)

        # ---------- panel derecho ----------
        der = tk.Frame(body, bg=S.BLANCO)
        der.grid(row=0, column=1, sticky="nsew")
        der.rowconfigure(1, weight=1)
        der.columnconfigure(0, weight=1)

        # ----- monitor de navegadores -----
        mon = tk.Frame(der, bg=S.BLANCO)
        mon.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        cabm = tk.Frame(mon, bg=S.BLANCO)
        cabm.pack(fill="x")
        tk.Label(cabm, text="MONITOR DE NAVEGADORES", bg=S.BLANCO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        self.lbl_avance = tk.Label(cabm, text="", bg=S.BLANCO, fg=S.TXT_SUAVE,
                                   font=("Segoe UI", 9))
        self.lbl_avance.pack(side="right")
        self.mon = ttk.Treeview(mon, columns=("nav", "condado", "estado"),
                                show="headings", height=2)
        for c, txt, anch in (("nav", "Navegador", 85),
                             ("condado", "Condado", 170),
                             ("estado", "Que esta haciendo", 500)):
            self.mon.heading(c, text=txt)
            self.mon.column(c, width=anch, anchor="w", stretch=c == "estado")
        self.mon.tag_configure("par", background=S.FILA_PAR)
        self.mon.tag_configure("impar", background=S.FILA_IMPAR)
        self.mon.pack(fill="x", pady=(3, 0))

        # ----- pestanas -----
        self.nb = ttk.Notebook(der)
        self.nb.grid(row=1, column=0, sticky="nsew")
        self.props = PanelPropiedades(self.nb, al_cambiar=self.programar_resumen)
        self.resumen = PanelResumen(self.nb, self.props,
                                    ir_a_propiedades=lambda: self.nb.select(self.props))
        self.calendario = PanelCalendario(self.nb, self.props,
                                          ir_a_propiedades=lambda: self.nb.select(self.props))
        self.sampling = PanelSampling(self.nb)
        self.nb.add(self.props, text="  Propiedades  ")
        self.nb.add(self.resumen, text="  Resumen  ")
        self.nb.add(self.calendario, text="  Calendario  ")
        self.nb.add(self.sampling, text="  Sampling  ")
        self.nb.bind("<<NotebookTabChanged>>", lambda _: self.programar_resumen(50))

        # ---------- barra de estado ----------
        bar = tk.Frame(self.root, bg=S.AZUL_CLARO)
        bar.pack(fill="x")
        self.status = tk.StringVar(value="Listo.")
        tk.Label(bar, textvariable=self.status, bg=S.AZUL_CLARO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 9)).pack(side="left", padx=14, pady=6)
        self.prog = ttk.Progressbar(bar, mode="indeterminate", length=200,
                                    style="Blue.Horizontal.TProgressbar")
        self.prog.pack(side="right", padx=14, pady=6)

        self.refrescar_condados()

    # ==================== filtros de condados ====================
    def refrescar_condados(self, *_):
        sel = [self.lb_estados.get(i) for i in self.lb_estados.curselection()]
        estados_sel = sel if sel else self.estados
        q = self.buscar_var.get().strip().lower()
        self.filtrados = [s for s in self.sitios
                          if s["Estado"] in estados_sel and q in s["Condado"].lower()]
        self.lb_cond.delete(0, "end")
        for s in self.filtrados:
            self.lb_cond.insert("end", f'{s["Estado"]} - {s["Condado"]}')
        self.lbl_cond.config(text=f"{len(self.filtrados)} disponibles")

    def _elegidos(self):
        idxs = self.lb_cond.curselection()
        return [self.filtrados[i] for i in idxs] if idxs else list(self.filtrados)

    # ---------- navegadores / RAM ----------
    def _n_nav(self):
        try:
            return max(1, min(int(self.sp_nav.get()), config.MAX_NAVEGADORES))
        except Exception:
            return None

    def _corriendo(self):
        return str(self.btn_iniciar["state"]) == "disabled"

    def actualizar_reco(self, repetir=False):
        if not self._corriendo():      # con la busqueda andando la RAM libre ya incluye los Chrome
            reco, total, libre = recursos.recomendados()
            self.reco = reco
            n = self._n_nav()
            txt = f"RAM {total:.1f} GB, libre {libre:.1f} GB -> recomendado: {reco}"
            if n and n > reco:
                txt += f"\n{n} puede poner lento el equipo o fallar"
                self.lbl_reco.config(text=txt, fg="#C62828")
            else:
                self.lbl_reco.config(text=txt, fg=S.TXT_SUAVE)
        if repetir:
            self.root.after(5000, lambda: self.actualizar_reco(repetir=True))

    def usar_recomendado(self):
        self.actualizar_reco()
        self.n_nav.set(self.reco)
        self.actualizar_reco()

    def _leer_fecha(self, w):
        if HAS_CAL:
            return w.get_date()
        try:
            return datetime.strptime(w.get().strip(), "%m/%d/%Y").date()
        except Exception:
            return None

    # ==================== resumen ====================
    def programar_resumen(self, ms=800):
        """El resumen se recalcula de a tandas (y solo si la pestana esta a la vista)."""
        if self._resumen_pend:
            self.root.after_cancel(self._resumen_pend)
        self._resumen_pend = self.root.after(ms, self._refrescar_resumen)

    def _refrescar_resumen(self):
        self._resumen_pend = None
        visible = self.nb.select()
        if visible == str(self.resumen):
            self.resumen.refrescar(self.resumenes)
        else:
            self.resumen.resumenes = self.resumenes
        if visible == str(self.calendario):
            self.calendario.refrescar()

    # ==================== ejecucion ====================
    def _bloquear(self, corriendo):
        est = "disabled" if corriendo else "normal"
        self.btn_iniciar["state"] = est
        self.sp_nav["state"] = est
        self.btn_abrir["state"] = est
        self.btn_actualizar["state"] = est
        self.btn_base["state"] = est
        self.e_usuario["state"] = est
        self.e_password["state"] = est
        self.btn_pausa.config(text="Pausar", state="normal" if corriendo else "disabled")
        self.btn_parar["state"] = "normal" if corriendo else "disabled"

    def iniciar(self):
        elegidos = self._elegidos()
        if not elegidos:
            messagebox.showwarning("Aviso", "No hay condados para procesar.")
            return
        usuario, password = self.v_usuario.get().strip(), self.v_password.get()
        if not usuario or not password:
            messagebox.showwarning("Cuenta", "Escribe el usuario y la contrasena de RealAuction.")
            return
        self.desde = self._leer_fecha(self.de_desde) or date.today()
        self.hasta = self._leer_fecha(self.de_hasta) if self.usar_hasta.get() else None
        n = self._n_nav()
        if n is None:
            messagebox.showwarning("Aviso", "Cantidad de navegadores invalida.")
            return
        self.n_nav.set(n)
        self.actualizar_reco()
        if n > self.reco and not messagebox.askyesno(
                "Muchos navegadores",
                f"Elegiste {n} navegadores y para la RAM libre se recomiendan {self.reco}.\n"
                f"Cada uno usa ~{config.MB_POR_NAVEGADOR} MB. Continuar igual?"):
            return
        self.n_navegadores = n
        # no hace falta preguntar: todo lo encontrado ya queda en la base de datos

        self._bloquear(True)
        self.btn_descargar["state"] = "disabled"
        self.resumenes = []
        self.props.set_datos([])
        self.calendario.reiniciar()
        self.resumen.refrescar(self.resumenes)
        self.control = Control()
        self.reset_monitor(len(elegidos))
        self.status.set(f"Trabajando... ({len(elegidos)} condados)")
        self.prog.start(12)

        self.modo = "busqueda"
        incremental = self.v_incremental.get()
        t = threading.Thread(target=self._run, daemon=True, args=(
            lambda notificar: scraper.ejecutar(
                elegidos, self.desde, self.hasta, notificar=notificar, control=self.control,
                n_navegadores=self.n_navegadores, usuario=usuario, password=password,
                incremental=incremental),))
        t.start()
        self.root.after(150, self._poll)

    # ---------- base de datos / actualizaciones ----------
    def cargar_base(self, silencioso=False):
        """Muestra lo guardado en la base (subastas de hoy en adelante)."""
        try:
            db.iniciar()
            db.marcar_pasadas()
            filas = db.cargar(desde=date.today())
            info = db.resumen()
        except Exception as e:
            if not silencioso:
                messagebox.showerror("Base de datos", str(e))
            return
        self.resumenes = []
        self.props.limpiar()
        self.calendario.reiniciar()
        self.props.set_datos(filas)
        self.resumen.refrescar(self.resumenes)
        self.btn_descargar["state"] = "normal" if filas else "disabled"
        por = info["por_estatus"]
        ult = (info["ultimo_barrido"] or "nunca").replace("T", " ")[:16]
        self.status.set(f"Base de datos: {len(filas)} subastas de hoy en adelante "
                        f"({por.get(db.ACTIVA, 0)} activas, {por.get(db.REDIMIDA, 0)} redimidas, "
                        f"{por.get(db.VENDIDA, 0)} vendidas) | ultima revision: {ult}")

    def revisar_actualizaciones(self):
        VentanaActualizaciones(self.root, self.iniciar_actualizacion)

    def iniciar_actualizacion(self, subastas):
        usuario, password = self.v_usuario.get().strip(), self.v_password.get()
        if not usuario or not password:
            messagebox.showwarning("Cuenta", "Escribe el usuario y la contrasena de RealAuction.")
            return
        tareas = scraper.tareas_actualizacion(subastas, self.sitios)
        if not tareas:
            messagebox.showwarning("Actualizaciones", "No se encontro el sitio de esos condados.")
            return
        n = self._n_nav() or 1
        self.n_navegadores = n
        self._bloquear(True)
        self.control = Control()
        self.reset_monitor(len(tareas))
        self.modo = "actualizacion"
        self.resumenes = []
        dias = sum(len(t["fechas"]) for t in tareas)
        self.status.set(f"Revisando {dias} dias en {len(tareas)} condados...")
        self.prog.start(12)
        t = threading.Thread(target=self._run, daemon=True, args=(
            lambda notificar: scraper.ejecutar_actualizacion(
                tareas, notificar=notificar, control=self.control, n_navegadores=n,
                usuario=usuario, password=password),))
        t.start()
        self.root.after(150, self._poll)

    # ---------- monitor ----------
    def reset_monitor(self, cantidad):
        self.mon.delete(*self.mon.get_children())
        nombres = scraper.nombres_navegadores(cantidad, self.n_navegadores)
        self.mon.configure(height=min(len(nombres), 5))
        for i, nombre in enumerate(nombres):
            self.mon.insert("", "end", iid=nombre,
                            values=(nombre, "", "esperando turno para abrir..."),
                            tags=("par" if i % 2 == 0 else "impar",))
        self.lbl_avance.config(text="")

    def actualizar_monitor(self, ev):
        if ev.get("tipo") == "condado":
            self.agregar_resultados(ev["filas"], ev["resumen"])
            return
        if ev.get("tipo") == "total":
            self.lbl_avance.config(text=f"{ev['hechos']}/{ev['total']} condados listos")
            if self.control and not self.control.pausado and not self.control.detenido:
                self.status.set(f"Trabajando... {ev['hechos']}/{ev['total']} condados")
            return
        nav = ev.get("nav")
        if not nav:
            return
        if not self.mon.exists(nav):
            i = len(self.mon.get_children())
            self.mon.insert("", "end", iid=nav, values=(nav, "", ""),
                            tags=("par" if i % 2 == 0 else "impar",))
        self.mon.set(nav, "condado", ev.get("condado", ""))
        self.mon.set(nav, "estado", ev.get("accion", ""))

    def _run(self, trabajo):
        try:
            todas, resumenes = trabajo(lambda ev: self.cola.put(("ev", ev)))
            self.cola.put(("done", todas, resumenes))
        except Exception as e:
            self.cola.put(("error", str(e)))

    def _poll(self):
        try:
            while True:
                msg = self.cola.get_nowait()
                if msg[0] == "ev":
                    self.actualizar_monitor(msg[1])
                elif msg[0] == "done":
                    self._terminado(msg[1], msg[2])
                    return
                elif msg[0] == "error":
                    self.prog.stop()
                    self.status.set(f"Error: {msg[1]}")
                    self._bloquear(False)
                    return
        except queue.Empty:
            pass
        self.root.after(150, self._poll)

    def _terminado(self, todas, resumenes):
        if self.modo == "actualizacion":
            return self._terminado_actualizacion(todas, resumenes)
        self.prog.stop()
        # los resultados ya fueron entrando en vivo; por las dudas se sincroniza
        if len(todas) != len(self.resultados):
            self.props.set_datos(list(todas))
        if len(resumenes) != len(self.resumenes):
            self.resumenes = list(resumenes)
        self.props.aplicar()
        self.resumen.refrescar(self.resumenes)
        detenido = bool(self.control and self.control.detenido)
        for nav in self.mon.get_children():
            self.mon.set(nav, "condado", "")
            self.mon.set(nav, "estado", "detenido" if detenido else "terminado")
        completos = sum(1 for r in resumenes
                        if not r["Estatus"].startswith(("no revisado", "detenido")))
        ok = sum(1 for r in resumenes if r["Estatus"] == "ok")
        sin_acceso = [r["Condado"] for r in resumenes if r["Estatus"].startswith("sin acceso")]
        if detenido:
            txt = (f"Detenido: {len(todas)} propiedades | "
                   f"{completos} de {len(resumenes)} condados completos.")
        else:
            txt = (f"Listo: {len(todas)} propiedades | "
                   f"{ok}/{len(resumenes)} condados con resultados.")
        if sin_acceso:
            txt += f"  Sin acceso en {len(sin_acceso)} (revisar usuario/contrasena)."
        self.status.set(txt)
        self.lbl_avance.config(text=f"{completos}/{len(resumenes)} condados completos")
        self._bloquear(False)
        self.btn_descargar["state"] = "normal" if self.resultados else "disabled"

    def _terminado_actualizacion(self, todas, resumenes):
        self.prog.stop()
        self.resumenes = list(resumenes)
        self.props.aplicar()
        self.programar_resumen(50)
        for nav in self.mon.get_children():
            self.mon.set(nav, "condado", "")
            self.mon.set(nav, "estado", "terminado")
        suma = {}
        for r in resumenes:
            for k in ("Siguen", "Redimidas", "Vendidas", "Canceladas", "No aparecen", "Nuevas"):
                suma[k] = suma.get(k, 0) + r.get(k, 0)
        sin_acceso = [r["Condado"] for r in resumenes if r["Estatus"].startswith("sin acceso")]
        txt = (f"Actualizacion lista: {suma.get('Siguen', 0)} siguen activas, "
               f"{suma.get('Redimidas', 0)} redimidas (pagaron), {suma.get('Vendidas', 0)} vendidas, "
               f"{suma.get('Canceladas', 0)} canceladas, {suma.get('No aparecen', 0)} ya no aparecen, "
               f"{suma.get('Nuevas', 0)} nuevas.")
        if sin_acceso:
            txt += f" Sin acceso en {len(sin_acceso)} condados."
        self.status.set(txt)
        self._bloquear(False)
        self.btn_descargar["state"] = "normal" if self.resultados else "disabled"
        messagebox.showinfo("Revisar actualizaciones", txt.replace(": ", ":\n", 1).replace(", ", "\n"))

    # ---------- pausar / parar ----------
    def pausar_reanudar(self):
        if not self.control or self.control.detenido:
            return
        if self.control.pausado:
            self.control.reanudar()
            self.btn_pausa.config(text="Pausar")
            self.prog.start(12)
            self.status.set("Trabajando... (reanudado)")
        else:
            self.control.pausar()
            self.btn_pausa.config(text="Reanudar")
            self.prog.stop()
            self.status.set(f"En pausa: {len(self.resultados)} propiedades encontradas hasta "
                            f"ahora. Cada navegador se frena al terminar su paso actual.")

    def parar(self):
        if not self.control or self.control.detenido:
            return
        self.control.parar()
        self.btn_pausa["state"] = "disabled"
        self.btn_parar["state"] = "disabled"
        self.prog.start(12)
        self.status.set("Deteniendo... cada navegador corta al terminar su paso actual.")

    def agregar_resultados(self, filas, resumen):
        """Suma los resultados de un condado recien terminado, en vivo."""
        self.resumenes.append(resumen)
        if filas and self.modo == "actualizacion":
            self.props.fusionar(list(filas))
        elif filas:
            self.props.agregar(list(filas))
            self.btn_descargar["state"] = "normal"
        else:
            self.programar_resumen()

    # ==================== Excel ====================
    def descargar(self):
        if not self.resultados:
            return
        estados = {r.get("Estado", "") for r in self.resultados}
        try:
            hoja = storage.guardar_resultados(self.resultados, self.resumenes,
                                              self.desde, self.hasta, estados)
            messagebox.showinfo("Guardado", f"Guardado en la hoja '{hoja}'\n{config.LIBRO}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def abrir_guardada(self):
        try:
            hojas = storage.listar_busquedas()
        except Exception as e:
            messagebox.showerror("Error", str(e))
            return
        if not hojas:
            messagebox.showinfo("Busquedas guardadas",
                                f"Todavia no hay busquedas guardadas en {config.LIBRO}.")
            return

        win = tk.Toplevel(self.root)
        win.title("Abrir busqueda guardada")
        win.configure(bg=S.BLANCO)
        win.transient(self.root)
        win.grab_set()
        tk.Label(win, text="Elige una busqueda (hoja del Excel):", bg=S.BLANCO, fg=S.AZUL_OSC,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        lb = tk.Listbox(win, height=12, width=42, bg=S.BLANCO, relief="flat",
                        highlightthickness=1, highlightbackground=S.BORDE,
                        selectbackground=S.AZUL, selectforeground=S.BLANCO)
        for h in reversed(hojas):
            lb.insert("end", h)
        lb.pack(fill="both", expand=True, padx=14)
        lb.selection_set(0)

        def abrir(*_):
            sel = lb.curselection()
            if not sel:
                return
            hoja = lb.get(sel[0])
            win.destroy()
            try:
                filas, resumenes = storage.leer_busqueda(hoja)
            except Exception as e:
                messagebox.showerror("Error", str(e))
                return
            if not filas:
                messagebox.showinfo("Busqueda", "Esa hoja no tiene propiedades.")
                return
            self.resumenes = resumenes
            self.props.limpiar()
            self.calendario.reiniciar()
            self.props.set_datos(filas)
            self.resumen.refrescar(self.resumenes)
            self.btn_descargar["state"] = "disabled"      # ya esta guardada
            self.status.set(f"Busqueda '{hoja}' abierta: {len(filas)} propiedades.")

        lb.bind("<Double-1>", abrir)
        ttk.Button(win, text="Abrir", style="Azul.TButton", command=abrir).pack(
            fill="x", padx=14, pady=12)


def main():
    sitios = cargar_sitios()
    root = tk.Tk()
    app = App(root, sitios)
    root.after(200, lambda: app.cargar_base(silencioso=True))   # lo guardado aparece al abrir
    root.mainloop()
