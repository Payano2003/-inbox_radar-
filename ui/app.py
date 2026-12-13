"""
Ventana principal de Inbox Radar (CustomTkinter).

El análisis y las consultas de red corren en un bucle asyncio en un hilo
aparte (TrabajadorAsync); los resultados vuelven a la ventana por una cola
que se lee cada 100 ms, porque Tk solo puede tocarse desde su propio hilo.
"""
import asyncio
import logging
import os
import queue
import sys
import threading
import webbrowser
from concurrent.futures import CancelledError, Future
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

import customtkinter as ctk

from config.settings import (
    BASE_DIR, DB_PATH, IS_FROZEN, OUTPUT_DIR, RESOURCE_DIR, REPORT_CSV, VIP_CSV,
)
from config.update_settings import AUTO_UPDATE
from core import analizador, instalador
from core.database import DatabaseManager
from core.preferencias import (
    Preferencias, guardar_api_key_hibp, guardar_proxies, leer_proxies,
)
from core.updater import check_for_updates, perform_update
from platforms.hibp_check import leer_api_key

logger = logging.getLogger(__name__)

ICONO_ICO = RESOURCE_DIR / "assets" / "inbox_radar.ico"
ICONO_PNG = RESOURCE_DIR / "assets" / "inbox_radar.png"

VERDE = "#22c55e"
COLOR_ESTADO = {  # (tema claro, tema oscuro)
    "Confirmado": ("#15803d", "#4ade80"),
    "Disponible": ("#475569", "#a3a3a3"),
    "Pendiente": ("#b45309", "#fbbf24"),
}
TEXTO_ESTADO = {"Confirmado": "● Encontrado", "Disponible": "○ No encontrado", "Pendiente": "◌ Pendiente"}
TEMAS = {"Oscuro": "dark", "Claro": "light", "Sistema": "system"}
TODAS_PLATAFORMAS = "Todas las plataformas"


# ====================================================================== hilo asyncio
class TrabajadorAsync:
    """Bucle asyncio en un hilo de fondo para no bloquear la ventana."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="asyncio").start()

    def enviar(self, coro) -> Future:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)


# ====================================================================== utilidades UI
def fuente(tam=13, negrita=False):
    return ctk.CTkFont(family="Segoe UI", size=tam, weight="bold" if negrita else "normal")


def tarjeta(padre, titulo=None, subtitulo=None):
    marco = ctk.CTkFrame(padre, corner_radius=12)
    if titulo:
        ctk.CTkLabel(marco, text=titulo, font=fuente(15, True), anchor="w").pack(
            fill="x", padx=16, pady=(14, 0 if subtitulo else 8))
    if subtitulo:
        ctk.CTkLabel(marco, text=subtitulo, font=fuente(12), anchor="w", justify="left",
                     text_color=("gray40", "gray60"), wraplength=560).pack(fill="x", padx=16, pady=(2, 8))
    return marco


def colorear_tabla(tabla):
    oscuro = ctk.get_appearance_mode() == "Dark"
    for estado, (claro, osc) in COLOR_ESTADO.items():
        tabla.tag_configure(estado, foreground=osc if oscuro else claro)


def crear_tabla(padre, columnas):
    """Treeview con barra de desplazamiento. columnas: [(id, título, ancho, estirar)]."""
    marco = ctk.CTkFrame(padre, fg_color="transparent")
    tabla = ttk.Treeview(marco, columns=[c[0] for c in columnas], show="headings",
                         style="Radar.Treeview", selectmode="extended")
    for cid, titulo, ancho, estirar in columnas:
        tabla.heading(cid, text=titulo, anchor="w")
        tabla.column(cid, width=ancho, minwidth=60, stretch=estirar, anchor="w")
    colorear_tabla(tabla)
    barra = ctk.CTkScrollbar(marco, command=tabla.yview)
    tabla.configure(yscrollcommand=barra.set)
    tabla.pack(side="left", fill="both", expand=True)
    barra.pack(side="right", fill="y")
    return marco, tabla


# ====================================================================== ventana
class App(ctk.CTk):
    def __init__(self, version: str):
        self.prefs = Preferencias.cargar()
        ctk.set_appearance_mode(self.prefs.tema)
        ctk.set_default_color_theme("green")
        super().__init__()

        self.version = version
        self.cola: "queue.Queue" = queue.Queue()
        self.trabajador = TrabajadorAsync()
        self.db = DatabaseManager(DB_PATH)
        self.analisis: Future | None = None
        self.ultimos_correos: list[str] = []
        self.ultimos_preparados: list[str] = []
        self.encontrados = 0
        self.plataformas = analizador.crear_plataformas(self.prefs)

        self.title("Inbox Radar")
        self.geometry("1160x740")
        self.minsize(980, 640)
        self._poner_icono()
        self._estilo_tabla()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._barra_lateral()
        self.paginas = {
            "analizar": self._pagina_analizar(),
            "resultados": self._pagina_resultados(),
            "ajustes": self._pagina_ajustes(),
            "acerca": self._pagina_acerca(),
        }
        self.mostrar("analizar")

        self.after(100, self._leer_cola)
        if IS_FROZEN and AUTO_UPDATE:
            self.after(1500, lambda: self.buscar_actualizacion(silencioso=True))
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

    # ------------------------------------------------------------------ base
    def _poner_icono(self):
        if ICONO_ICO.exists():
            # CustomTkinter pone su propio icono a los 200 ms: se sustituye después
            self.after(250, lambda: self.iconbitmap(str(ICONO_ICO)))
        if ICONO_PNG.exists():
            self.logo = tk.PhotoImage(file=str(ICONO_PNG)).subsample(4)  # 64 px

    def _estilo_tabla(self):
        oscuro = ctk.get_appearance_mode() == "Dark"
        fondo, texto, cab = ("#232323", "#e5e5e5", "#1a1a1a") if oscuro else ("#fafafa", "#171717", "#e4e4e4")
        estilo = ttk.Style(self)
        estilo.theme_use("clam")
        estilo.configure("Radar.Treeview", background=fondo, fieldbackground=fondo, foreground=texto,
                         rowheight=28, borderwidth=0, font=("Segoe UI", 10))
        estilo.configure("Radar.Treeview.Heading", background=cab, foreground=texto, relief="flat",
                         font=("Segoe UI", 10, "bold"), padding=6)
        estilo.map("Radar.Treeview", background=[("selected", "#15803d")], foreground=[("selected", "white")])
        estilo.map("Radar.Treeview.Heading", background=[("active", cab)])
        estilo.layout("Radar.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        for tabla in (getattr(self, "tabla_analisis", None), getattr(self, "tabla_hist", None)):
            if tabla is not None:
                colorear_tabla(tabla)

    def _barra_lateral(self):
        barra = ctk.CTkFrame(self, width=210, corner_radius=0)
        barra.grid(row=0, column=0, sticky="nsw")
        barra.grid_propagate(False)
        cabecera = ctk.CTkFrame(barra, fg_color="transparent")
        cabecera.pack(pady=(26, 22), padx=18, fill="x")
        if hasattr(self, "logo"):
            ctk.CTkLabel(cabecera, text="", image=self.logo).pack(side="left")
        ctk.CTkLabel(cabecera, text="Inbox\nRadar", font=fuente(20, True), justify="left").pack(
            side="left", padx=10)

        self.botones_nav = {}
        for clave, texto in (("analizar", "  Analizar"), ("resultados", "  Resultados"),
                             ("ajustes", "  Ajustes"), ("acerca", "  Acerca de")):
            b = ctk.CTkButton(barra, text=texto, anchor="w", height=40, corner_radius=8,
                              font=fuente(14), fg_color="transparent",
                              text_color=("gray15", "gray90"), hover_color=("gray75", "gray25"),
                              command=lambda c=clave: self.mostrar(c))
            b.pack(fill="x", padx=12, pady=3)
            self.botones_nav[clave] = b

        self.estado_lateral = ctk.CTkLabel(barra, text="", font=fuente(11), wraplength=180,
                                           text_color=("gray40", "gray60"))
        self.estado_lateral.pack(side="bottom", pady=(0, 6), padx=12)
        ctk.CTkLabel(barra, text=f"v{self.version}", font=fuente(11),
                     text_color=("gray40", "gray55")).pack(side="bottom", pady=(0, 4))

    def mostrar(self, clave):
        for c, pagina in self.paginas.items():
            pagina.grid_remove()
            self.botones_nav[c].configure(fg_color="transparent")
        self.paginas[clave].grid(row=0, column=1, sticky="nsew", padx=24, pady=20)
        self.botones_nav[clave].configure(fg_color=("gray75", "gray25"))
        if clave == "resultados":
            self.recargar_resultados()

    def _titulo(self, padre, texto, subtitulo):
        ctk.CTkLabel(padre, text=texto, font=fuente(24, True), anchor="w").pack(fill="x")
        ctk.CTkLabel(padre, text=subtitulo, font=fuente(13), anchor="w",
                     text_color=("gray40", "gray60")).pack(fill="x", pady=(0, 14))

    # ------------------------------------------------------------------ Analizar
    def _pagina_analizar(self):
        p = ctk.CTkFrame(self, fg_color="transparent")
        self._titulo(p, "Analizar correos",
                     "Pega o importa una lista de correos y comprueba en qué plataformas aparecen.")

        arriba = ctk.CTkFrame(p, fg_color="transparent")
        arriba.pack(fill="x")
        arriba.grid_columnconfigure(0, weight=3)
        arriba.grid_columnconfigure(1, weight=2)

        # Correos
        t = tarjeta(arriba, "Correos", "Uno por línea. Se quitan duplicados y formatos no válidos.")
        t.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.texto_correos = ctk.CTkTextbox(t, height=170, font=("Consolas", 12), corner_radius=8)
        self.texto_correos.pack(fill="both", expand=True, padx=16)
        self.texto_correos.insert("1.0", analizador.leer_correos_guardados())
        self.texto_correos.bind("<KeyRelease>", lambda e: self._contar_correos())
        fila = ctk.CTkFrame(t, fg_color="transparent")
        fila.pack(fill="x", padx=16, pady=12)
        ctk.CTkButton(fila, text="Importar .txt", width=110, command=self._importar).pack(side="left")
        ctk.CTkButton(fila, text="Vaciar", width=80, fg_color="transparent", border_width=1,
                      text_color=("gray15", "gray90"),
                      command=lambda: (self.texto_correos.delete("1.0", "end"), self._contar_correos())
                      ).pack(side="left", padx=8)
        self.lbl_cuenta = ctk.CTkLabel(fila, text="", font=fuente(12), text_color=("gray40", "gray60"))
        self.lbl_cuenta.pack(side="right")

        # Plataformas
        t2 = tarjeta(arriba, "Plataformas")
        t2.grid(row=0, column=1, sticky="nsew")
        self.marco_plataformas = ctk.CTkFrame(t2, fg_color="transparent")
        self.marco_plataformas.pack(fill="x", padx=16)
        self.var_mx = tk.BooleanVar(value=self.prefs.validar_mx)
        ctk.CTkSwitch(t2, text="Descartar dominios que no reciben correo", variable=self.var_mx,
                      font=fuente(12), command=self._guardar_mx).pack(anchor="w", padx=16, pady=(10, 14))
        self._pintar_plataformas()

        # Acción y progreso
        accion = ctk.CTkFrame(p, fg_color="transparent")
        accion.pack(fill="x", pady=14)
        self.btn_iniciar = ctk.CTkButton(accion, text="▶  Iniciar análisis", height=42, width=200,
                                         font=fuente(14, True), command=self._iniciar_o_detener)
        self.btn_iniciar.pack(side="left")
        self._colores_btn = (self.btn_iniciar.cget("fg_color"), self.btn_iniciar.cget("hover_color"))
        prog = ctk.CTkFrame(accion, fg_color="transparent")
        prog.pack(side="left", fill="x", expand=True, padx=(18, 0))
        self.barra = ctk.CTkProgressBar(prog, height=10)
        self.barra.set(0)
        self.barra.pack(fill="x", pady=(6, 4))
        self.lbl_progreso = ctk.CTkLabel(prog, text="Listo para analizar.", font=fuente(12), anchor="w",
                                         text_color=("gray40", "gray60"))
        self.lbl_progreso.pack(fill="x")

        # Resultados de esta ejecución
        t3 = tarjeta(p)
        t3.pack(fill="both", expand=True)
        cab = ctk.CTkFrame(t3, fg_color="transparent")
        cab.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(cab, text="Resultados de este análisis", font=fuente(15, True)).pack(side="left")
        self.btn_exp_vip = ctk.CTkButton(cab, text="Exportar VIP", width=110, state="disabled",
                                         command=lambda: self._exportar_analisis(vip=True))
        self.btn_exp_vip.pack(side="right")
        self.btn_exp = ctk.CTkButton(cab, text="Exportar CSV", width=110, state="disabled",
                                     command=lambda: self._exportar_analisis(vip=False))
        self.btn_exp.pack(side="right", padx=8)
        marco, self.tabla_analisis = crear_tabla(t3, [
            ("email", "Correo", 300, False), ("plataforma", "Plataforma", 150, False),
            ("estado", "Estado", 130, False), ("detalle", "Detalle", 380, True)])
        marco.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self._contar_correos()
        return p

    def _pintar_plataformas(self):
        for w in self.marco_plataformas.winfo_children():
            w.destroy()
        self.vars_plataformas = {}
        for plat in self.plataformas:
            motivo = plat.motivo_no_disponible()
            var = tk.BooleanVar(value=not motivo and plat.nombre not in self.prefs.plataformas_desactivadas)
            cb = ctk.CTkCheckBox(self.marco_plataformas, text=plat.nombre, variable=var, font=fuente(13),
                                 command=self._guardar_seleccion)
            cb.pack(anchor="w", pady=(6, 0))
            if motivo:
                cb.configure(state="disabled")
                aviso = ctk.CTkLabel(self.marco_plataformas, text="Necesita una API key · Configurar →",
                                     font=fuente(11, True), text_color="#f59e0b", cursor="hand2")
                aviso.pack(anchor="w", padx=28)
                aviso.bind("<Button-1>", lambda e: self.mostrar("ajustes"))
            self.vars_plataformas[plat.nombre] = (var, plat, motivo)

    def _guardar_seleccion(self):
        self.prefs.plataformas_desactivadas = [
            n for n, (var, _, motivo) in self.vars_plataformas.items() if not motivo and not var.get()]
        self.prefs.guardar()

    def _guardar_mx(self):
        self.prefs.validar_mx = bool(self.var_mx.get())
        self.prefs.guardar()

    def _texto_correos(self):
        return self.texto_correos.get("1.0", "end")

    def _contar_correos(self):
        n = len(analizador.leer_lineas(self._texto_correos()))
        self.lbl_cuenta.configure(text=f"{n} línea{'s' if n != 1 else ''}")

    def _importar(self):
        ruta = filedialog.askopenfilename(title="Importar correos",
                                          filetypes=[("Texto", "*.txt *.csv"), ("Todos", "*.*")])
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8-sig", errors="replace") as f:
                contenido = f.read()
        except OSError as e:
            messagebox.showerror("Inbox Radar", f"No se pudo leer el archivo:\n{e}")
            return
        # Admite CSV: se queda con lo que parezca un correo en cada línea
        lineas = []
        for linea in contenido.splitlines():
            partes = [x.strip().strip('"') for x in linea.replace(";", ",").split(",")]
            lineas += [x for x in partes if "@" in x] or ([linea.strip()] if linea.strip() else [])
        actual = self._texto_correos().strip()
        self.texto_correos.delete("1.0", "end")
        self.texto_correos.insert("1.0", "\n".join(([actual] if actual else []) + lineas))
        self._contar_correos()

    def _iniciar_o_detener(self):
        if self.analisis and not self.analisis.done():
            self.analisis.cancel()
            self.btn_iniciar.configure(state="disabled", text="Deteniendo…")
            return
        lineas = analizador.leer_lineas(self._texto_correos())
        if not lineas:
            messagebox.showinfo("Inbox Radar", "Escribe o importa al menos un correo.")
            return
        seleccionadas = [plat for var, plat, motivo in self.vars_plataformas.values()
                         if var.get() and not motivo]
        if not seleccionadas:
            messagebox.showinfo("Inbox Radar", "Marca al menos una plataforma.")
            return

        analizador.guardar_correos(self._texto_correos())
        self.tabla_analisis.delete(*self.tabla_analisis.get_children())
        self.encontrados = 0
        self.ultimos_preparados = []
        self.btn_exp.configure(state="disabled")
        self.btn_exp_vip.configure(state="disabled")
        self.btn_iniciar.configure(text="■  Detener", fg_color="#dc2626", hover_color="#b91c1c")
        self.barra.configure(mode="indeterminate")
        self.barra.start()
        self.lbl_progreso.configure(text="Preparando la lista…")

        validar_mx, cola, db = bool(self.var_mx.get()), self.cola, self.db

        async def trabajo():
            prep = await analizador.preparar_correos(lineas, validar_mx)
            cola.put(("preparado", prep))
            if prep.correos:
                await analizador.analizar(
                    prep.correos, seleccionadas, db,
                    al_resultado=lambda r: cola.put(("resultado", r)),
                    al_progreso=lambda h, t: cola.put(("progreso", h, t)))
            return prep.correos

        self.analisis = self.trabajador.enviar(trabajo())
        self.analisis.add_done_callback(lambda f: cola.put(("fin", f)))

    def _fin_analisis(self, futuro: Future):
        self.barra.stop()
        self.barra.configure(mode="determinate")
        self.btn_iniciar.configure(state="normal", text="▶  Iniciar análisis",
                                   fg_color=self._colores_btn[0], hover_color=self._colores_btn[1])
        try:
            correos = futuro.result()
            texto = (f"Análisis terminado: {len(correos)} correo{'s' if len(correos) != 1 else ''}, "
                     f"{self.encontrados} resultado{'s' if self.encontrados != 1 else ''} encontrado"
                     f"{'s' if self.encontrados != 1 else ''}.")
        except CancelledError:
            correos = self.ultimos_preparados
            texto = "Análisis detenido. Lo ya comprobado queda guardado en Resultados."
        except Exception as e:
            logger.exception("Error en el análisis")
            correos = []
            texto = "El análisis falló."
            messagebox.showerror("Inbox Radar", f"Error durante el análisis:\n{e}")
        self.lbl_progreso.configure(text=texto)
        self.ultimos_correos = correos or []
        if self.ultimos_correos:
            self.barra.set(1 if texto.startswith("Análisis terminado") else self.barra.get())
            self.btn_exp.configure(state="normal")
            self.btn_exp_vip.configure(state="normal")
            # Mostrar también lo que ya estaba guardado de ejecuciones anteriores
            vistos = {(self.tabla_analisis.set(i, "email"), self.tabla_analisis.set(i, "plataforma"))
                      for i in self.tabla_analisis.get_children()}
            for fila in analizador.filas_de_correos(self.db, self.ultimos_correos, self.plataformas):
                if (fila["email"], fila["plataforma"]) not in vistos:
                    self._fila_analisis(fila, previo=True)

    def _fila_analisis(self, r, previo=False):
        detalle = r["detalle"] + ("  (de un análisis anterior)" if previo else "")
        self.tabla_analisis.insert("", "end", tags=(r["estado"],), values=(
            r["email"], r["plataforma"], TEXTO_ESTADO.get(r["estado"], r["estado"]), detalle))

    def _exportar_analisis(self, vip: bool):
        filas = analizador.filas_de_correos(self.db, self.ultimos_correos, self.plataformas)
        if vip:
            filas = analizador.solo_vip(filas)
        self._guardar_csv(filas, VIP_CSV if vip else REPORT_CSV)

    def _guardar_csv(self, filas, sugerido):
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        ruta = filedialog.asksaveasfilename(
            title="Guardar CSV", initialdir=str(OUTPUT_DIR), initialfile=sugerido.name,
            defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if not ruta:
            return
        try:
            analizador.exportar_csv(ruta, filas)
        except OSError as e:
            messagebox.showerror("Inbox Radar", f"No se pudo guardar:\n{e}")
            return
        if messagebox.askyesno("Inbox Radar", f"Guardadas {len(filas)} filas en:\n{ruta}\n\n¿Abrir la carpeta?"):
            os.startfile(os.path.dirname(ruta))

    # ------------------------------------------------------------------ cola
    def _leer_cola(self):
        try:
            while True:
                msg = self.cola.get_nowait()
                tipo = msg[0]
                if tipo == "preparado":
                    prep = msg[1]
                    self.ultimos_preparados = prep.correos
                    self.barra.stop()
                    self.barra.configure(mode="determinate")
                    self.barra.set(0)
                    avisos = []
                    if prep.descartados_formato:
                        avisos.append(f"{prep.descartados_formato} duplicados o no válidos")
                    if prep.sin_mx:
                        avisos.append(f"{len(prep.sin_mx)} con dominio que no recibe correo")
                    if avisos:
                        self.lbl_progreso.configure(text="Descartados: " + ", ".join(avisos) + ".")
                elif tipo == "resultado":
                    r = msg[1]
                    if r["estado"] == "Confirmado":
                        self.encontrados += 1
                    self._fila_analisis(r)
                elif tipo == "progreso":
                    hechos, total = msg[1], msg[2]
                    self.barra.set(hechos / total if total else 1)
                    self.lbl_progreso.configure(
                        text=f"{hechos} / {total} correos  ·  {self.encontrados} encontrados")
                elif tipo == "fin":
                    self._fin_analisis(msg[1])
                elif tipo == "llamar":
                    msg[1]()
        except queue.Empty:
            pass
        self.after(100, self._leer_cola)

    def en_ventana(self, funcion):
        """Ejecuta funcion en el hilo de la ventana (desde cualquier hilo)."""
        self.cola.put(("llamar", funcion))

    # ------------------------------------------------------------------ Resultados
    def _pagina_resultados(self):
        p = ctk.CTkFrame(self, fg_color="transparent")
        self._titulo(p, "Resultados", "Todo lo analizado, también en ejecuciones anteriores.")

        filtros = ctk.CTkFrame(p, fg_color="transparent")
        filtros.pack(fill="x", pady=(0, 10))
        self.ent_buscar = ctk.CTkEntry(filtros, width=280, placeholder_text="Buscar correo o detalle…")
        self.ent_buscar.pack(side="left")
        self.ent_buscar.bind("<KeyRelease>", lambda e: self._filtrar())
        self.var_f_estado = tk.StringVar(value="Todos los estados")
        ctk.CTkOptionMenu(filtros, variable=self.var_f_estado, width=170,
                          values=["Todos los estados", "Encontrado", "No encontrado", "Pendiente"],
                          command=lambda v: self._filtrar()).pack(side="left", padx=8)
        self.var_f_plat = tk.StringVar(value=TODAS_PLATAFORMAS)
        self.menu_f_plat = ctk.CTkOptionMenu(
            filtros, variable=self.var_f_plat, width=190, command=lambda v: self._filtrar(),
            values=[TODAS_PLATAFORMAS] + [x.nombre for x in self.plataformas])
        self.menu_f_plat.pack(side="left")
        self.var_vinculados = tk.BooleanVar(value=False)
        ctk.CTkSwitch(filtros, text="Solo vinculados", variable=self.var_vinculados,
                      font=fuente(12), command=self._filtrar).pack(side="left", padx=12)

        t = tarjeta(p)
        t.pack(fill="both", expand=True)
        marco, self.tabla_hist = crear_tabla(t, [
            ("fecha", "Fecha", 140, False), ("email", "Correo", 290, False),
            ("plataforma", "Plataforma", 140, False), ("estado", "Estado", 130, False),
            ("detalle", "Detalle", 360, True)])
        marco.pack(fill="both", expand=True, padx=16, pady=16)
        pie = ctk.CTkFrame(p, fg_color="transparent")
        pie.pack(fill="x", pady=(10, 0))
        self.lbl_hist = ctk.CTkLabel(pie, text="", font=fuente(12), text_color=("gray40", "gray60"), anchor="w")
        self.lbl_hist.pack(side="left")
        ctk.CTkButton(pie, text="Abrir carpeta", width=120, fg_color="transparent", border_width=1,
                      text_color=("gray15", "gray90"),
                      command=lambda: (OUTPUT_DIR.mkdir(parents=True, exist_ok=True),
                                       os.startfile(OUTPUT_DIR))).pack(side="right")
        ctk.CTkButton(pie, text="Exportar VIP", width=120,
                      command=lambda: self._guardar_csv(analizador.solo_vip(self.filas_filtradas), VIP_CSV)
                      ).pack(side="right", padx=8)
        ctk.CTkButton(pie, text="Exportar lo mostrado", width=160,
                      command=lambda: self._guardar_csv(self.filas_filtradas, REPORT_CSV)
                      ).pack(side="right")
        self.filas_hist, self.filas_filtradas = [], []
        return p

    def recargar_resultados(self):
        self.filas_hist = analizador.historial(self.db, self.plataformas)
        # El desplegable lista las plataformas que realmente tienen resultados
        # (incluidas las desactivadas), más las activas aunque aún no tengan.
        nombres = [x.nombre for x in self.plataformas]
        for f in self.filas_hist:
            if f["plataforma"] not in nombres:
                nombres.append(f["plataforma"])
        self.menu_f_plat.configure(values=[TODAS_PLATAFORMAS] + nombres)
        if self.var_f_plat.get() not in [TODAS_PLATAFORMAS] + nombres:
            self.var_f_plat.set(TODAS_PLATAFORMAS)
        self._filtrar()

    def _filtrar(self):
        texto = self.ent_buscar.get().strip().lower()
        estado = {"Encontrado": "Confirmado", "No encontrado": "Disponible",
                  "Pendiente": "Pendiente"}.get(self.var_f_estado.get())
        if self.var_vinculados.get():   # "vinculado" = tiene cuenta en esa plataforma
            estado = "Confirmado"
        plat = self.var_f_plat.get()
        plat = None if plat == TODAS_PLATAFORMAS else plat
        self.filas_filtradas = [
            f for f in self.filas_hist
            if (not estado or f["estado"] == estado) and (not plat or f["plataforma"] == plat)
            and (not texto or texto in f["email"] or texto in (f["detalle"] or "").lower())]
        self.tabla_hist.delete(*self.tabla_hist.get_children())
        for f in self.filas_filtradas:
            self.tabla_hist.insert("", "end", tags=(f["estado"],), values=(
                f["fecha_analisis"], f["email"], f["plataforma"],
                TEXTO_ESTADO.get(f["estado"], f["estado"]), f["detalle"]))
        correos = len({f["email"] for f in self.filas_filtradas})
        nombre_plat = self.var_f_plat.get()
        if self.var_vinculados.get() and nombre_plat != TODAS_PLATAFORMAS:
            self.lbl_hist.configure(
                text=f"{correos} correo{'s' if correos != 1 else ''} vinculado"
                     f"{'s' if correos != 1 else ''} a {nombre_plat}")
        else:
            encontrados = sum(f["estado"] == "Confirmado" for f in self.filas_filtradas)
            self.lbl_hist.configure(text=f"{len(self.filas_filtradas)} resultados de {correos} correos  ·  "
                                         f"{encontrados} encontrados")

    # ------------------------------------------------------------------ Ajustes
    def _pagina_ajustes(self):
        p = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._titulo(p, "Ajustes", "Se guardan junto al programa.")

        # HIBP
        t = tarjeta(p, "Have I Been Pwned",
                    "Comprueba si un correo aparece en filtraciones de datos conocidas. Necesita una "
                    "API key de pago. La clave nunca se envía por los proxies.")
        t.pack(fill="x", pady=(0, 14))
        fila = ctk.CTkFrame(t, fg_color="transparent")
        fila.pack(fill="x", padx=16)
        self.var_key = tk.StringVar(value=leer_api_key() or "")
        self.ent_key = ctk.CTkEntry(fila, textvariable=self.var_key, show="•", width=360,
                                    placeholder_text="API key")
        self.ent_key.pack(side="left")
        ctk.CTkButton(fila, text="Mostrar", width=80, fg_color="transparent", border_width=1,
                      text_color=("gray15", "gray90"),
                      command=lambda: self.ent_key.configure(
                          show="" if self.ent_key.cget("show") else "•")).pack(side="left", padx=8)
        enlace = ctk.CTkLabel(fila, text="Conseguir una API key ↗", text_color=VERDE, cursor="hand2",
                              font=fuente(12, True))
        enlace.pack(side="left", padx=8)
        enlace.bind("<Button-1>", lambda e: webbrowser.open("https://haveibeenpwned.com/API/Key"))
        fila2 = ctk.CTkFrame(t, fg_color="transparent")
        fila2.pack(fill="x", padx=16, pady=12)
        ctk.CTkLabel(fila2, text="Consultas por minuto de tu plan:", font=fuente(12)).pack(side="left")
        self.var_rpm = tk.StringVar(value=str(self.prefs.hibp_rpm))
        ctk.CTkEntry(fila2, textvariable=self.var_rpm, width=70).pack(side="left", padx=8)
        ctk.CTkButton(fila2, text="Guardar", width=100, command=self._guardar_hibp).pack(side="left", padx=8)
        self.lbl_hibp = ctk.CTkLabel(fila2, text="", font=fuente(12))
        self.lbl_hibp.pack(side="left")

        # Proxies
        t = tarjeta(p, "Proxies (opcional)",
                    "Uno por línea: ip:puerto o ip:puerto:usuario:contraseña. Se usan para Gravatar.")
        t.pack(fill="x", pady=(0, 14))
        self.texto_proxies = ctk.CTkTextbox(t, height=90, font=("Consolas", 12))
        self.texto_proxies.pack(fill="x", padx=16)
        self.texto_proxies.insert("1.0", leer_proxies())
        fila = ctk.CTkFrame(t, fg_color="transparent")
        fila.pack(fill="x", padx=16, pady=12)
        ctk.CTkButton(fila, text="Guardar", width=100, command=self._guardar_proxies).pack(side="left")
        self.lbl_proxies = ctk.CTkLabel(fila, text="", font=fuente(12))
        self.lbl_proxies.pack(side="left", padx=10)

        # Apariencia
        t = tarjeta(p, "Apariencia")
        t.pack(fill="x", pady=(0, 14))
        fila = ctk.CTkFrame(t, fg_color="transparent")
        fila.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkLabel(fila, text="Tema:", font=fuente(12)).pack(side="left")
        nombre_tema = {v: k for k, v in TEMAS.items()}[self.prefs.tema]
        ctk.CTkSegmentedButton(fila, values=list(TEMAS), command=self._cambiar_tema,
                               variable=tk.StringVar(value=nombre_tema)).pack(side="left", padx=10)
        return p

    def _guardar_hibp(self):
        try:
            rpm = int(self.var_rpm.get())
            if rpm < 1:
                raise ValueError
        except ValueError:
            self.lbl_hibp.configure(text="Las consultas por minuto deben ser un número ≥ 1.", text_color="#f59e0b")
            return
        guardar_api_key_hibp(self.var_key.get())
        self.prefs.hibp_rpm = rpm
        self.prefs.guardar()
        self.plataformas = analizador.crear_plataformas(self.prefs)
        self._pintar_plataformas()
        self.lbl_hibp.configure(text="✓ Guardado", text_color=VERDE)

    def _guardar_proxies(self):
        guardar_proxies(self.texto_proxies.get("1.0", "end"))
        n = len([l for l in leer_proxies().splitlines() if l.strip()])
        self.lbl_proxies.configure(text=f"✓ Guardado ({n} prox{'ies' if n != 1 else 'y'})", text_color=VERDE)

    def _cambiar_tema(self, nombre):
        self.prefs.tema = TEMAS[nombre]
        self.prefs.guardar()
        ctk.set_appearance_mode(self.prefs.tema)
        self._estilo_tabla()

    # ------------------------------------------------------------------ Acerca de
    def _pagina_acerca(self):
        p = ctk.CTkFrame(self, fg_color="transparent")
        self._titulo(p, "Acerca de", "Inbox Radar")
        t = tarjeta(p)
        t.pack(fill="x")
        fila = ctk.CTkFrame(t, fg_color="transparent")
        fila.pack(fill="x", padx=20, pady=20)
        if hasattr(self, "logo"):
            ctk.CTkLabel(fila, text="", image=self.logo).pack(side="left", padx=(0, 16))
        info = ctk.CTkFrame(fila, fg_color="transparent")
        info.pack(side="left", fill="x")
        ctk.CTkLabel(info, text=f"Inbox Radar {self.version}", font=fuente(18, True), anchor="w").pack(fill="x")
        ctk.CTkLabel(info, anchor="w", justify="left", font=fuente(12), text_color=("gray40", "gray60"),
                     text="Comprueba listas de correos en Gravatar y en las filtraciones de datos de "
                          "Have I Been Pwned.\nDatos de filtraciones: Have I Been Pwned (haveibeenpwned.com)."
                     ).pack(fill="x")

        botones = ctk.CTkFrame(t, fg_color="transparent")
        botones.pack(fill="x", padx=20, pady=(0, 20))
        ctk.CTkButton(botones, text="Buscar actualizaciones", width=180,
                      command=lambda: self.buscar_actualizacion(silencioso=False)).pack(side="left")
        ctk.CTkButton(botones, text="Abrir carpeta de datos", width=170, fg_color="transparent",
                      border_width=1, text_color=("gray15", "gray90"),
                      command=lambda: os.startfile(BASE_DIR)).pack(side="left", padx=8)
        if IS_FROZEN and instalador.esta_instalado_aqui():
            ctk.CTkButton(botones, text="Desinstalar…", width=120, fg_color="transparent",
                          border_width=1, border_color="#dc2626", text_color="#dc2626",
                          hover_color=("#fee2e2", "#450a0a"),
                          command=self.desinstalar).pack(side="right")
        ctk.CTkLabel(p, anchor="w", justify="left", font=fuente(12), text_color=("gray40", "gray60"),
                     wraplength=760, text=(
                         f"Datos del programa: {BASE_DIR}\n\n"
                         "Usa esta herramienta solo con correos propios o con consentimiento de sus "
                         "titulares, y respetando los términos de cada servicio. Las direcciones de correo "
                         "son datos personales.")).pack(fill="x", pady=16)
        return p

    # ------------------------------------------------------------------ actualizaciones
    def buscar_actualizacion(self, silencioso: bool):
        if not IS_FROZEN:
            if not silencioso:
                messagebox.showinfo("Inbox Radar", "Las actualizaciones solo funcionan en la versión instalada (.exe).")
            return
        self.estado_lateral.configure(text="Buscando actualizaciones…")

        def al_terminar(f: Future):
            def ui():
                self.estado_lateral.configure(text="")
                info = None if f.cancelled() or f.exception() else f.result()
                if not info:
                    if not silencioso:
                        messagebox.showinfo("Inbox Radar", f"Ya tienes la última versión ({self.version}).")
                    return
                if messagebox.askyesno("Actualización disponible",
                                       f"Hay una versión nueva de Inbox Radar: {info['version']} "
                                       f"(tienes la {self.version}).\n\n¿Actualizar ahora? "
                                       "El programa se cerrará y se abrirá de nuevo."):
                    self._instalar_actualizacion(info)
            self.en_ventana(ui)

        self.trabajador.enviar(check_for_updates()).add_done_callback(al_terminar)

    def _instalar_actualizacion(self, info):
        if self.analisis and not self.analisis.done():
            messagebox.showinfo("Inbox Radar", "Espera a que termine el análisis o detenlo antes de actualizar.")
            return
        self.estado_lateral.configure(text="Descargando y verificando la actualización…")

        def al_terminar(f: Future):
            def ui():
                ok = not f.cancelled() and not f.exception() and f.result()
                if ok:
                    self.destroy()
                    os._exit(0)  # el .bat sustituye el .exe en cuanto el proceso termina
                self.estado_lateral.configure(text="")
                messagebox.showerror("Inbox Radar",
                                     "No se pudo descargar o verificar la actualización (firma o suma no "
                                     "válidas, o sin conexión). Sigues con la versión actual.")
            self.en_ventana(ui)

        self.trabajador.enviar(perform_update(info)).add_done_callback(al_terminar)

    # ------------------------------------------------------------------ desinstalar / cerrar
    def desinstalar(self):
        if confirmar_desinstalacion(self):
            self.destroy()
            os._exit(0)

    def _cerrar(self):
        if self.analisis and not self.analisis.done():
            if not messagebox.askyesno("Inbox Radar", "Hay un análisis en curso. ¿Detenerlo y salir?"):
                return
            self.analisis.cancel()
        self.destroy()


def confirmar_desinstalacion(padre=None) -> bool:
    """Pregunta y desinstala. True si se desinstaló (el programa debe cerrarse)."""
    if not messagebox.askyesno("Desinstalar Inbox Radar",
                               "¿Seguro que quieres desinstalar Inbox Radar de este equipo?", parent=padre):
        return False
    borrar = messagebox.askyesno(
        "Desinstalar Inbox Radar",
        "¿Borrar también tus datos?\n\nHistorial de análisis, resultados exportados, lista de correos, "
        "API key y ajustes.\n\nSí: borrarlo todo  ·  No: conservarlos para una futura instalación",
        icon="warning", parent=padre)
    try:
        instalador.desinstalar(borrar_datos=borrar)
    except Exception as e:
        messagebox.showerror("Inbox Radar", f"No se pudo desinstalar:\n{e}", parent=padre)
        return False
    messagebox.showinfo("Inbox Radar", "Inbox Radar se ha desinstalado.", parent=padre)
    return True
