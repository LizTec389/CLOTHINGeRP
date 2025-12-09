# app_complete_lilac_fixed.py
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import pyodbc
import hashlib
import os
import csv
import traceback
from datetime import datetime

# ---------------- CONFIG ----------------
CONN_STRING = (
    "Driver={ODBC Driver 17 for SQL Server};"
    "Server=LIZETH;"
    "Database=CLOTHINGeRP;"
    "Trusted_Connection=Yes;"
    "TrustServerCertificate=Yes;"
)

SHOP_NAME = "H&M Centro"
SHOP_ADDRESS = "Av. Principal 123 - Monterrey"

# LILAC palette and fonts
BG = "#FAF7FF"
PANEL = "#FFFFFF"
ACCENT = "#9B59B6"        # lilac / amethyst
ACCENT_LIGHT = "#F3E8FB"
TEXT = "#2B1B2E"
BADGE = "#E24B4B"
FONT_TITLE = ("Segoe UI", 14, "bold")
FONT_NORMAL = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)

# ---------------- Helpers: hashing + const-time compare ----------------
def compute_sha256_hex(text: str) -> str:
    if text is None:
        text = ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest().lower()

def are_equal_constant_time(a: str, b: str) -> bool:
    if a is None or b is None: return False
    if len(a) != len(b): return False
    diff = 0
    for x, y in zip(a, b):
        diff |= (ord(x) ^ ord(y))
    return diff == 0

# ---------------- AuthManager ----------------
class AuthManager:
    def __init__(self, conn_string: str):
        if not conn_string:
            raise ValueError("connection string required")
        self.conn_string = conn_string

    def _get_conn(self):
        return pyodbc.connect(self.conn_string, timeout=5)

    def authenticate_client(self, email: str, password: str):
        if not email or password is None:
            return False, -1, None
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_Cliente, Nombre, PasswordHash FROM CLIENTE WHERE Email = ?;", email.strip())
                row = cur.fetchone()
                if not row:
                    return False, -1, None
                cid = int(row[0])
                nombre = str(row[1]) if row[1] is not None else None
                stored = row[2]
                if isinstance(stored, (bytes, bytearray)): stored = stored.hex()
                stored = (stored or "").lower()
                computed = compute_sha256_hex(password)
                ok = are_equal_constant_time(computed, stored)
                return ok, (cid if ok else -1), (nombre if ok else None)
        except Exception as e:
            print("AUTH CLIENT ERROR:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "Fallo al autenticar cliente. Revisa la consola.")
            return False, -1, None

    def authenticate_employee(self, email: str, password: str):
        """
        Autentica empleado y devuelve:
          (ok: bool, empleadoId: int, nombre: str or None, roles: list[str])
        """
        if not email or password is None:
            return False, -1, None, []

        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_Empleado, Nombre, ContraseñaHash FROM EMPLEADO WHERE Email = ?;", email.strip())
                row = cur.fetchone()
                if not row:
                    return False, -1, None, []
                eid = int(row[0])
                nombre = str(row[1]) if row[1] is not None else None
                stored = row[2]
                if isinstance(stored, (bytes, bytearray)): stored = stored.hex()
                stored = (stored or "").lower()
                computed = compute_sha256_hex(password)
                ok = are_equal_constant_time(computed, stored)
                if not ok:
                    return False, -1, None, []

                # obtener roles (vista agregada o joins directos)
                roles = []
                try:
                    # intenta vista agregada
                    cur.execute("SELECT Roles FROM vw_Empleado_RolesAgregado WHERE ID_Empleado = ?;", eid)
                    r = cur.fetchone()
                    if r and r[0]:
                        roles = [s.strip() for s in str(r[0]).split(",") if s.strip()]
                except Exception:
                    try:
                        cur.execute("""
                            SELECT r.Nombre
                            FROM EMPLEADO_ROL er
                            JOIN ROL_SISTEMA r ON er.ID_RolSistema = r.ID_RolSistema
                            WHERE er.ID_Empleado = ?;
                        """, eid)
                        rows = cur.fetchall()
                        roles = [str(x[0]).strip() for x in rows if x and x[0]]
                    except Exception:
                        roles = []

                return True, eid, nombre, roles

        except Exception as e:
            print("AUTH EMP ERROR:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "Fallo al autenticar empleado. Revisa la consola.")
            return False, -1, None, []



# ---------------- SystemERPWindow (updated) ----------------
class SystemERPWindow(tk.Toplevel):
    def __init__(self, master, empleado_id, empleado_nombre, roles=None):
        super().__init__(master)
        self.empleado_id = empleado_id
        self.empleado_nombre = empleado_nombre or "Empleado"
        self.roles = roles or []
        self.title(f"SystemERP - {self.empleado_nombre}")
        self.geometry("1000x700")
        self.configure(bg=BG)

        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", pady=(8,6))
        tk.Label(header, text="SystemERP", fg=TEXT, bg=BG, font=("Segoe UI", 18, "bold")).pack(side="left", padx=12)
        tk.Label(header, text=f"Empleado: {self.empleado_nombre} (ID {self.empleado_id})", fg=TEXT, bg=BG).pack(side="right", padx=12)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=6)

        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="y", padx=(0,12))

        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="both", expand=True)

        # Left controls
        tk.Label(left, text="Almacén:", fg=TEXT, bg=BG).pack(anchor="w", pady=(4,0))
        self.cmbAlmacen = ttk.Combobox(left, state="readonly", width=34)
        self.cmbAlmacen.pack(anchor="w", pady=(2,6))
        self.cmbAlmacen.bind("<<ComboboxSelected>>", lambda e: self.on_almacen_changed())

        tk.Label(left, text="Motivos (Devoluciones):", fg=TEXT, bg=BG).pack(anchor="w", pady=(6,0))
        self.cmbDevolucion = ttk.Combobox(left, state="readonly", width=34)
        self.cmbDevolucion.pack(anchor="w", pady=(2,6))
        self.cmbDevolucion.bind("<<ComboboxSelected>>", lambda e: self.on_motivo_selected())

        tk.Label(left, text="Vistas Ventas:", fg=TEXT, bg=BG).pack(anchor="w", pady=(6,0))
        self.cmbVentas = ttk.Combobox(left, state="readonly", width=34)
        self.cmbVentas.pack(anchor="w", pady=(2,6))
        self.cmbVentas.bind("<<ComboboxSelected>>", lambda e: self.on_ventas_changed())

        # Buttons (only one "Cargar Movimientos")
        btns = tk.Frame(left, bg=BG)
        btns.pack(anchor="w", pady=(8,8))
        self.btnCargarMovimientos = tk.Button(btns, text="Cargar Movimientos", bg=ACCENT, fg="white", command=self.btn_cargar_movimientos)
        self.btnCargarMovimientos.pack(fill="x", pady=4)
        # kept one button for update by motivo and one for export/clear
        self.btnActualizar = tk.Button(btns, text="Actualizar Vista según Motivo", bg=ACCENT, fg="white", command=self.btn_actualizar)
        self.btnActualizar.pack(fill="x", pady=4)
        self.btnClear = tk.Button(btns, text="Clear Grid", bg=ACCENT_LIGHT, fg=TEXT, command=self.btn_clear)
        self.btnClear.pack(fill="x", pady=4)
        self.btnExport = tk.Button(btns, text="Exportar CSV", bg="#4CAF50", fg="white", command=self.export_grid_to_csv)
        self.btnExport.pack(fill="x", pady=4)

        # Right: placeholder for data grid (starts EMPTY)
        self.grid_container = tk.Frame(right, bg=BG)
        self.grid_container.pack(fill="both", expand=True)
        self._create_treeview_empty()

        self.lblPermisos = tk.Label(self, text="Permisos: cargando...", fg=TEXT, bg=BG)
        self.lblPermisos.pack(anchor="w", padx=12, pady=(4,8))

        # internal maps
        self._almacen_map = {}   # display_name -> id
        self._motivo_map = {}    # display_name -> id

        self.load_initial_state()

    def _get_conn(self):
        return pyodbc.connect(CONN_STRING, timeout=5)

    def _create_treeview_empty(self):
        for w in self.grid_container.winfo_children():
            w.destroy()
        tv = ttk.Treeview(self.grid_container, columns=("c0",), show="headings", height=20)
        tv.heading("c0", text="(sin datos)")
        tv.column("c0", anchor="w")
        tv.pack(fill="both", expand=True)
        self.dgvVistas = tv

    def _recreate_treeview_with_columns(self, real_cols):
        for w in self.grid_container.winfo_children():
            w.destroy()
        internal_cols = [f"c{i}" for i in range(len(real_cols))] if real_cols else ["c0"]
        tv = ttk.Treeview(self.grid_container, columns=internal_cols, show="headings")
        for i, (internal, real) in enumerate(zip(internal_cols, real_cols if real_cols else [""])):
            heading = real if real is not None else ""
            try:
                tv.heading(internal, text=heading)
                width = max(100, min(400, 8 * len(str(heading) or "Column")))
                tv.column(internal, width=width, anchor="w")
            except Exception:
                pass
        tv.pack(fill="both", expand=True)
        self.dgvVistas = tv

    def load_initial_state(self):
        try:
            # ALWAYS load almacenes and motivos at startup so the combos are visible immediately
            self.cargar_almacenes_en_combo()
            self.cargar_motivos()

            # ventas combo
            self.cmbVentas['values'] = ["Ventas más recientes", "Ventas más antiguas"]
            try:
                self.cmbVentas.current(0)
            except Exception:
                pass

            # roles/permisos
            perms = set()
            roles = self.roles or []
            if not roles:
                try:
                    with self._get_conn() as conn:
                        cur = conn.cursor()
                        cur.execute("SELECT r.Nombre FROM EMPLEADO_ROL er JOIN ROL_SISTEMA r ON er.ID_RolSistema = r.ID_RolSistema WHERE er.ID_Empleado = ?", self.empleado_id)
                        roles = [r[0] for r in cur.fetchall() if r and r[0]]
                except Exception:
                    roles = []

            print("Roles detectados para empleado", self.empleado_id, ":", roles)

            # detect admin robusto
            is_admin = False
            try:
                if any(('admin' in str(r).lower() or 'administrador' in str(r).lower()) for r in roles):
                    is_admin = True
                else:
                    with self._get_conn() as conn:
                        cur = conn.cursor()
                        cur.execute("SELECT TOP 1 ID_RolSistema FROM EMPLEADO_ROL WHERE ID_Empleado = ?", self.empleado_id)
                        rr = cur.fetchone()
                        if rr and rr[0] == 1:
                            is_admin = True
            except Exception:
                pass

            if not is_admin and (not roles) and self.empleado_id == 1:
                print("Forzando Admin por ID_Empleado == 1")
                is_admin = True

            if is_admin:
                try:
                    with self._get_conn() as conn:
                        cur = conn.cursor()
                        cur.execute("SELECT Nombre FROM PERMISO")
                        perms = set([r[0].strip() for r in cur.fetchall() if r and r[0]])
                        print("Usuario es ADMIN -> permisos cargados:", perms)
                except Exception:
                    perms = set()
            else:
                perms = self.obtener_permisos_desde_bd(self.empleado_id)

            print("Permisos finales aplicados:", perms)
            self.aplicar_permisos_segun_empleado(perms)
            # leave grid empty until user loads something
            self._create_treeview_empty()
        except Exception as e:
            print("Error load_initial_state:", e)
            traceback.print_exc()

    # ---------------- DB helpers ----------------
    def cargar_almacenes_en_combo(self):
        """
        Siempre llena el combo con los almacenes (muestra), y mantiene mapeo display->id.
        """
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_Almacen, Nombre FROM ALMACEN ORDER BY Nombre;")
                rows = cur.fetchall()
                items = [(None, "-- Todos los almacenes --")] + [(int(r[0]), str(r[1])) for r in rows]
                display_list = [it[1] for it in items]
                # crear map estable: nombre mostrado -> id
                self._almacen_map = {it[1]: it[0] for it in items}
                # set values and default selection
                self.cmbAlmacen['values'] = display_list
                try:
                    self.cmbAlmacen.current(0)
                except Exception:
                    pass
        except Exception as e:
            print("Error cargar_almacenes_en_combo:", e)
            traceback.print_exc()
            # fallback with at least placeholder
            self._almacen_map = {"-- Todos los almacenes --": None}
            self.cmbAlmacen['values'] = ["-- Todos los almacenes --"]
            try:
                self.cmbAlmacen.current(0)
            except:
                pass

    def cargar_motivos(self):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_Motivo, Descripcion FROM MOTIVO ORDER BY ID_Motivo;")
                rows = cur.fetchall()
                self.motivos = [(0, "--- Seleccione motivo ---")] + [(int(r[0]), str(r[1])) for r in rows] if rows else [(0, "--- Seleccione motivo ---")]
                self.cmbDevolucion['values'] = [m[1] for m in self.motivos]
                self._motivo_map = {m[1]: m[0] for m in self.motivos}
                try:
                    self.cmbDevolucion.current(0)
                except:
                    pass
        except Exception as e:
            print("Error cargar_motivos:", e)
            traceback.print_exc()
            self.motivos = [(0, "--- Seleccione motivo ---")]
            self.cmbDevolucion['values'] = [m[1] for m in self.motivos]
            self._motivo_map = {m[1]: m[0] for m in self.motivos}
            try:
                self.cmbDevolucion.current(0)
            except:
                pass

    def cargar_zonas_en_grid(self, idAlmacen):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                if idAlmacen is None:
                    sql = "SELECT ID_Almacen, NombreAlmacen, Zona, CantidadZona FROM dbo.Vista_StockPorZona ORDER BY NombreAlmacen, CantidadZona DESC;"
                    cur.execute(sql)
                else:
                    sql = "SELECT ID_Almacen, NombreAlmacen, Zona, CantidadZona FROM dbo.Vista_StockPorZona WHERE ID_Almacen = ? ORDER BY CantidadZona DESC;"
                    cur.execute(sql, int(idAlmacen))
                rows = cur.fetchall()
                cols = [c[0] for c in cur.description] if cur.description else []
                self._fill_treeview_from_rows(rows, cols)
        except Exception as e:
            print("Error cargar_zonas_en_grid:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudieron cargar zonas. Revisa la consola.")

    def cargar_vista_en_dgv(self, nombre_vista):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                if nombre_vista == "Vista_VentasRecientes":
                    sql = "SELECT * FROM Vista_VentasRecientes ORDER BY Fecha DESC;"
                elif nombre_vista == "Vista_VentasAntiguas":
                    sql = "SELECT * FROM Vista_VentasAntiguas ORDER BY Fecha ASC;"
                else:
                    sql = f"SELECT * FROM {nombre_vista};"
                cur.execute(sql)
                rows = cur.fetchall()
                cols = [c[0] for c in cur.description] if cur.description else []
                self._fill_treeview_from_rows(rows, cols)
        except Exception as e:
            print("Error cargar_vista_en_dgv:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudo cargar la vista. Revisa la consola.")

    def actualizar_dgv_segun_motivo(self, idMotivo):
        if not idMotivo: return
        nombre_vista = f"Vista_Devoluciones_Motivo{idMotivo}"
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                sql = f"SELECT * FROM {nombre_vista} ORDER BY Fecha DESC;"
                cur.execute(sql)
                rows = cur.fetchall()
                cols = [c[0] for c in cur.description] if cur.description else []
                self._fill_treeview_from_rows(rows, cols)
        except Exception as e:
            print("Error actualizar_dgv_segun_motivo:", e)
            traceback.print_exc()
            messagebox.showerror("Error", f"No se pudo cargar la vista para motivo {idMotivo}. Revisa la consola.")

    def _fill_treeview_from_rows(self, rows, real_cols):
        try:
            if not real_cols:
                self._create_treeview_empty()
                return
            self._recreate_treeview_with_columns(real_cols)
            for r in rows:
                vals = [("" if v is None else str(v)) for v in r]
                self.dgvVistas.insert("", "end", values=vals)
        except Exception as e:
            print("Error en _fill_treeview_from_rows:", e)
            traceback.print_exc()
            self._create_treeview_empty()

    # -------------- UI Actions --------------
    def on_almacen_changed(self):
        val = self.cmbAlmacen.get()
        if not val:
            self.cargar_zonas_en_grid(None)
            return
        idAlm = self._almacen_map.get(val)
        if idAlm is None:
            self.cargar_zonas_en_grid(None)
        else:
            self.cargar_zonas_en_grid(idAlm)

    def on_motivo_selected(self):
        val = self.cmbDevolucion.get()
        if not val:
            return
        idMot = self._motivo_map.get(val, 0)
        try:
            idMot = int(idMot)
        except:
            idMot = 0
        if idMot:
            self.actualizar_dgv_segun_motivo(idMot)

    def on_ventas_changed(self):
        sel = self.cmbVentas.get()
        if sel == "Ventas más recientes":
            self.cargar_vista_en_dgv("Vista_VentasRecientes")
        elif sel == "Ventas más antiguas":
            self.cargar_vista_en_dgv("Vista_VentasAntiguas")
        else:
            self._create_treeview_empty()

    def btn_cargar_movimientos(self):
        # único botón que queda para cargar movimientos (usa el cmbAlmacen para filtrar)
        val = self.cmbAlmacen.get()
        idAlm = self._almacen_map.get(val)
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                if idAlm in (None, ""):
                    sql = "SELECT * FROM vw_MovimientosConPrendaAlmacenes ORDER BY FechaHora DESC;"
                    cur.execute(sql)
                else:
                    sql = """
                        SELECT * FROM vw_MovimientosConPrendaAlmacenes
                        WHERE ID_AlmacenOrigen = ? OR ID_AlmacenDestino = ?
                        ORDER BY FechaHora DESC;
                    """
                    cur.execute(sql, int(idAlm), int(idAlm))
                rows = cur.fetchall()
                cols = [c[0] for c in cur.description] if cur.description else []
                self._fill_treeview_from_rows(rows, cols)
        except Exception as e:
            print("Error btn_cargar_movimientos:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudieron cargar movimientos. Revisa la consola.")

    def btn_actualizar(self):
        val = self.cmbDevolucion.get()
        if not val or val == "--- Seleccione motivo ---":
            messagebox.showwarning("Atención", "Selecciona un motivo antes de cargar la vista.")
            return
        idMot = self._motivo_map.get(val, 0)
        try:
            idMot = int(idMot)
        except:
            idMot = 0
        if idMot <= 0:
            messagebox.showwarning("Atención", "Selecciona un motivo válido.")
            return
        self.actualizar_dgv_segun_motivo(idMot)

    def btn_clear(self):
        self._create_treeview_empty()

    def export_grid_to_csv(self):
        children = self.dgvVistas.get_children()
        if not children:
            messagebox.showinfo("Exportar", "No hay datos para exportar.")
            return
        cols = self.dgvVistas["columns"]
        headers = [self.dgvVistas.heading(c)['text'] or c for c in cols]
        f = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV files","*.csv")], initialfile=f"Movimientos_{datetime.now():%Y%m%d_%H%M%S}.csv")
        if not f:
            return
        try:
            with open(f, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(headers)
                for iid in children:
                    vals = self.dgvVistas.item(iid)["values"]
                    writer.writerow(vals)
            messagebox.showinfo("Exportado", f"Movimientos exportados correctamente:\n{f}")
        except Exception as e:
            print("Error export_grid_to_csv:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudo exportar a CSV. Revisa la consola.")

    # -------------- Permisos --------------
    def obtener_permisos_desde_bd(self, idEmpleado):
        permisos = set()
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                try:
                    cur.execute("{CALL dbo.sp_GetPermisosPorEmpleado (?)}", idEmpleado)
                    rows = cur.fetchall()
                    for r in rows:
                        if r and len(r) > 1 and r[1]:
                            permisos.add(str(r[1]).strip())
                    return permisos
                except pyodbc.ProgrammingError as ex:
                    print("SP sp_GetPermisosPorEmpleado no disponible (fallback):", ex)
                except Exception as ex:
                    print("Error calling SP (fallback):", ex)

                # vista fallback
                try:
                    cur.execute("SELECT NombrePermiso FROM vw_Permisos_Por_Empleado WHERE ID_Empleado = ?", idEmpleado)
                    rows = cur.fetchall()
                    for r in rows:
                        if r and r[0]:
                            permisos.add(str(r[0]).strip())
                    if permisos:
                        return permisos
                except Exception as ex:
                    print("vw_Permisos_Por_Empleado no disponible (fallback):", ex)

                # joins directos
                try:
                    sql = """
                    SELECT DISTINCT p.Nombre
                    FROM PERMISO p
                    INNER JOIN ROL_PERMISO rp ON rp.ID_Permiso = p.ID_Permiso
                    INNER JOIN ROL_SISTEMA r ON r.ID_RolSistema = rp.ID_RolSistema
                    INNER JOIN EMPLEADO_ROL er ON er.ID_RolSistema = r.ID_RolSistema
                    WHERE er.ID_Empleado = ?
                    """
                    cur.execute(sql, idEmpleado)
                    for r in cur.fetchall():
                        if r and r[0]:
                            permisos.add(str(r[0]).strip())
                except Exception as ex:
                    print("Fallback joins directas falló:", ex)

        except Exception as ex:
            print("Error general obteniendo permisos:", ex)
            traceback.print_exc()
        return permisos

    def aplicar_permisos_segun_empleado(self, permisos_set):
        try:
            perms = set([p.lower() for p in permisos_set if p])
            roles_lower = set([r.lower() for r in (self.roles or []) if r])

            # By default disable interactive controls (but combos should keep values visible)
            try:
                self.cmbVentas.configure(state="disabled")
            except: pass
            try:
                self.cmbDevolucion.configure(state="disabled")
            except: pass
            try:
                self.btnActualizar.configure(state="disabled")
            except: pass
            try:
                self.cmbAlmacen.configure(state="disabled")
            except: pass
            try:
                self.btnCargarMovimientos.configure(state="disabled")
            except: pass

            def has_kw(*keywords):
                for k in keywords:
                    if any(k in p for p in perms):
                        return True
                return False

            # Ventas
            if has_kw("venta", "ventas") or any("venta" in r for r in roles_lower):
                try: self.cmbVentas.configure(state="readonly")
                except: pass

            # Devoluciones (incluye soporte/rh)
            if has_kw("devolu", "reembolso") or any(k in r for r in roles_lower for k in ("soporte","rh","recurs","soporte técnico")) or "procesar devoluciones" in perms:
                try:
                    self.cmbDevolucion.configure(state="readonly")
                    self.btnActualizar.configure(state="normal")
                except: pass

            # Inventario / movimientos
            # IMPORTANT: add explicit match for 'gerente' role so Gerente gets almacén access
            if has_kw("inventar", "almac", "stock", "movim", "inventario") or any("almac" in r or "invent" in r or "gerente" in r or "compras" in r for r in roles_lower):
                try:
                    self.btnCargarMovimientos.configure(state="normal")
                    self.cmbAlmacen.configure(state="readonly")
                except: pass

            # Admin / reportes
            if has_kw("admin", "report", "sistema", "config") or any("admin" in r for r in roles_lower):
                try:
                    self.btnActualizar.configure(state="normal")
                    self.btnCargarMovimientos.configure(state="normal")
                    self.cmbAlmacen.configure(state="readonly")
                except: pass

            # update label
            label_text = f"Permisos: {', '.join(sorted(permisos_set)) if permisos_set else 'Ninguno'} | Roles: {', '.join(self.roles) if self.roles else 'Ninguno'}"
            self.lblPermisos.config(text=label_text)
            print("aplicar_permisos_segun_empleado ->", label_text)
        except Exception as e:
            print("Error aplicar_permisos:", e)
            traceback.print_exc()

# ---------------- EmpleadoLogin ----------------
class EmpleadoLogin(tk.Toplevel):
    def __init__(self, master, auth_mgr: AuthManager, on_success):
        super().__init__(master)
        self.transient(master); self.grab_set()
        self.auth_mgr = auth_mgr; self.on_success = on_success
        self.title("Empleado - Login"); self.geometry("420x240"); self.configure(bg=BG)
        frame = tk.Frame(self, bg=BG, padx=12, pady=12); frame.pack(fill="both", expand=True)
        tk.Label(frame, text="Ingreso Empleado", fg=TEXT, bg=BG, font=("Segoe UI",12,"bold")).grid(row=0, column=0, columnspan=2, pady=(0,8))
        tk.Label(frame, text="Email:", fg=TEXT, bg=BG).grid(row=1, column=0, sticky="e")
        self.entEmail = tk.Entry(frame, width=36); self.entEmail.grid(row=1, column=1, pady=6)
        tk.Label(frame, text="Contraseña:", fg=TEXT, bg=BG).grid(row=2, column=0, sticky="e")
        self.entPwd = tk.Entry(frame, show="*", width=36); self.entPwd.grid(row=2, column=1, pady=6)
        self.btnIngresar = tk.Button(frame, text="Ingresar", bg=ACCENT, fg="white", command=self._on_ingresar); self.btnIngresar.grid(row=3, column=1, sticky="e", pady=12)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_ingresar(self):
        self.btnIngresar.config(state="disabled")
        email = self.entEmail.get().strip(); pwd = self.entPwd.get() or ""
        if not email or not pwd:
            messagebox.showwarning("Datos faltantes", "Introduce email y contraseña.")
            self.btnIngresar.config(state="normal"); return
        ok, emp_id, nombre, roles = self.auth_mgr.authenticate_employee(email, pwd)
        if ok:
            self.destroy(); self.on_success(emp_id, nombre, roles)
        else:
            messagebox.showerror("Acceso denegado", "Email o contraseña incorrecta."); self.btnIngresar.config(state="normal")

    def _on_close(self): self.destroy()


# ---------------- ScrollableFrame for catalog ----------------
class ScrollableFrame(ttk.Frame):
    def __init__(self, container, *args, **kwargs):
        super().__init__(container, *args, **kwargs)
        canvas = tk.Canvas(self, borderwidth=0, background=BG, highlightthickness=0)
        self.frame = ttk.Frame(canvas)
        vsb = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.create_window((0,0), window=self.frame, anchor="nw")
        self.frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        self.canvas = canvas

# ---------------- TiendaOnline (completa) ----------------
class TiendaOnline(tk.Toplevel):
    def __init__(self, master, cliente_id, cliente_nombre):
        super().__init__(master)
        self.master = master
        self.conn_string = CONN_STRING
        self.cliente_id = cliente_id
        self.cliente_nombre = cliente_nombre or "(Invitado)"
        self.title("CLOTHINGeRP - Tienda")
        self.geometry("1200x780")
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.auth_mgr = AuthManager(self.conn_string)
        self.products = []
        self.cart = {}
        self.motivos = []
        self.selected_motivo = (0, "--- Seleccione un motivo ---")

        # Header
        banner = tk.Frame(self, bg=ACCENT, height=80)
        banner.pack(fill="x")
        tk.Label(banner, text="CLOTHINGeRP", bg=ACCENT, fg="white", font=("Segoe UI", 20, "bold")).place(x=20, y=18)
        tk.Label(banner, text=f"Bienvenido, {self.cliente_nombre}", bg=ACCENT, fg="white", font=FONT_NORMAL).place(x=920, y=28)

        # Main layout
        content = tk.Frame(self, bg=BG)
        content.pack(fill="both", expand=True, padx=12, pady=12)

        left = tk.Frame(content, bg=BG)
        left.pack(side="left", fill="both", expand=True)

        right = tk.Frame(content, bg=BG, width=360)
        right.pack(side="right", fill="y")

        # Filters / Search
        filt = tk.Frame(left, bg=BG)
        filt.pack(fill="x", pady=(0,8))
        tk.Label(filt, text="Buscar", bg=BG).pack(side="left", padx=(6,2))
        self.search_var = tk.StringVar()
        ent_search = tk.Entry(filt, textvariable=self.search_var, width=28)
        ent_search.pack(side="left", padx=(0,8))
        ent_search.bind("<KeyRelease>", lambda e: self.refresh_catalog())

        # Labeled comboboxes (títulos)
        def labeled_cb(parent, title, width=14):
            fr = tk.Frame(parent, bg=BG)
            tk.Label(fr, text=title, bg=BG, font=FONT_SMALL).pack(anchor="w")
            cb = ttk.Combobox(fr, width=width, state="readonly")
            cb.pack(anchor="w", pady=2)
            return fr, cb

        cbframe = tk.Frame(left, bg=BG)
        cbframe.pack(fill="x", pady=(0,6))
        f_tipo, self.cmbTipo = labeled_cb(cbframe, "Tipo", 12); f_tipo.pack(side="left", padx=8)
        f_marca, self.cmbMarca = labeled_cb(cbframe, "Marca", 12); f_marca.pack(side="left", padx=8)
        f_talla, self.cmbTalla = labeled_cb(cbframe, "Tallas", 8); f_talla.pack(side="left", padx=8)
        for cb in (self.cmbTipo, self.cmbMarca, self.cmbTalla):
            cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_catalog())

        # Catalog area
        self.cards_area = ScrollableFrame(left)
        self.cards_area.pack(fill="both", expand=True)
        self.cols = 3

        # Sidebar: carrito + motivos + botones
        side_panel = tk.Frame(right, bg=PANEL, relief="groove", bd=1, padx=12, pady=12)
        side_panel.pack(fill="both", expand=True, padx=6, pady=6)

        tk.Label(side_panel, text="Carrito", font=("Segoe UI", 12, "bold"), bg=PANEL).pack(anchor="w")
        self.tree_cart = ttk.Treeview(side_panel, columns=("prod","qty","sub"), show="headings", height=8)
        self.tree_cart.heading("prod", text="Producto")
        self.tree_cart.heading("qty", text="Cant")
        self.tree_cart.heading("sub", text="Subtotal")
        self.tree_cart.column("prod", width=160)
        self.tree_cart.column("qty", width=40, anchor="center")
        self.tree_cart.column("sub", width=80, anchor="e")
        self.tree_cart.pack(fill="x", pady=(6,8))

        cart_btns = tk.Frame(side_panel, bg=PANEL)
        cart_btns.pack(fill="x")
        tk.Button(cart_btns, text="Eliminar seleccionado", command=self._remove_selected_cart).pack(side="left", padx=4)
        tk.Button(cart_btns, text="Vaciar", command=self.clear_cart).pack(side="left", padx=4)

        # Motivo + Devolver side-by-side
        motivo_row = tk.Frame(side_panel, bg=PANEL)
        tk.Label(motivo_row, text="Motivo devolución:", bg=PANEL).pack(anchor="w")
        motivo_row.pack(fill="x", pady=(10,4))
        self.cmbMotivo = ttk.Combobox(motivo_row, state="readonly", width=22)
        self.cmbMotivo.pack(side="left", padx=(0,6))
        self.cmbMotivo.bind("<<ComboboxSelected>>", self._on_motivo_selected)
        self.btnDevolver = tk.Button(motivo_row, text="Devolver", bg=BADGE, fg="white", command=self._open_cart_return)
        self.btnDevolver.pack(side="left")

        # Totales + Pago
        bottom_side = tk.Frame(side_panel, bg=PANEL)
        bottom_side.pack(fill="both", expand=True, pady=(12,0))
        self.lbl_total = tk.Label(bottom_side, text="Total: $0.00", font=("Segoe UI", 12, "bold"), bg=PANEL)
        self.lbl_total.pack(anchor="w", pady=(6,8))
        tk.Button(bottom_side, text="Pagar", bg=ACCENT, fg="white", command=self._on_pay).pack(fill="x", pady=(6,4))
        tk.Button(bottom_side, text="Ver tickets (carpeta)", command=self._open_tickets_folder).pack(fill="x")

        # Load filters/data/motivos
        self.load_filters()
        self.refresh_catalog()
        self.load_motivos()

    # ---------------- DB helpers ----------------
    def _get_conn(self):
        return pyodbc.connect(self.conn_string, timeout=5)

    def load_filters(self):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_TipoPrenda, Nombre FROM TIPOPRENDA ORDER BY Nombre;"); rows = cur.fetchall()
                self._fill_combobox(self.cmbTipo, rows, "(Todos)")
                cur.execute("SELECT ID_Marca, Nombre FROM MARCA ORDER BY Nombre;"); rows = cur.fetchall()
                self._fill_combobox(self.cmbMarca, rows, "(Todos)")
                cur.execute("SELECT ID_Talla, Nombre FROM TALLA ORDER BY ID_Talla;"); rows = cur.fetchall()
                self._fill_combobox(self.cmbTalla, rows, "(Todos)")
        except Exception as e:
            print("Error load_filters", e)
            traceback.print_exc()

    def _fill_combobox(self, cb, rows, placeholder="(Todos)"):
        items = [("", placeholder)] + [(str(r[0]), str(r[1])) for r in rows]
        cb['values'] = [it[1] for it in items]
        cb._mapping = {it[1]: it[0] for it in items}
        cb.set(placeholder)

    def load_motivos(self):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_Motivo, Descripcion FROM MOTIVO ORDER BY ID_Motivo;")
                rows = cur.fetchall()
                self.motivos = [(0, "--- Seleccione un motivo ---")] + [(int(r[0]), str(r[1])) for r in rows]
                self.cmbMotivo['values'] = [m[1] for m in self.motivos]
                self.cmbMotivo.current(0)
                self.selected_motivo = self.motivos[0]
        except Exception as e:
            print("Error cargando motivos:", e)
            traceback.print_exc()

    def _on_motivo_selected(self, ev=None):
        idx = self.cmbMotivo.current()
        if 0 <= idx < len(self.motivos):
            self.selected_motivo = self.motivos[idx]

    # ---------------- Catalog / cards ----------------
    def refresh_catalog(self):
        filtro = self.search_var.get().strip()
        tipo = self._combobox_value(self.cmbTipo)
        marca = self._combobox_value(self.cmbMarca)
        talla = self._combobox_value(self.cmbTalla)
        self.load_prendas(filtro, tipo, marca, None, None, None, talla)
        self._render_cards()

    def _combobox_value(self, cb):
        if not hasattr(cb, "_mapping"): return None
        v = cb.get()
        if not v or v in ("(Todos)", ""): return None
        return cb._mapping.get(v)

    def load_prendas(self, filtroNombre="", idTipo=None, idMarca=None, idMaterial=None, idSeccion=None, idGenero=None, idTalla=None):
        sql = """
        SELECT p.ID_Prenda, p.Nombre, p.PrecioVenta, p.Costo,
               p.ID_TipoPrenda, tp.Nombre AS TipoPrenda,
               p.ID_Marca, m.Nombre AS Marca,
               p.ID_Material, mat.Nombre AS Material,
               p.ID_Seccion, s.Nombre AS Seccion,
               p.ID_Genero, g.Nombre AS Genero,
               p.ID_Talla, t.Nombre AS Talla
        FROM PRENDA p
        LEFT JOIN TIPOPRENDA tp ON tp.ID_TipoPrenda = p.ID_TipoPrenda
        LEFT JOIN MARCA m ON m.ID_Marca = p.ID_Marca
        LEFT JOIN MATERIAL mat ON mat.ID_Material = p.ID_Material
        LEFT JOIN SECCION s ON s.ID_Seccion = p.ID_Seccion
        LEFT JOIN GENERO g ON g.ID_Genero = p.ID_Genero
        LEFT JOIN TALLA t ON t.ID_Talla = p.ID_Talla
        WHERE
            (? = '' OR p.Nombre LIKE '%' + ? + '%')
            AND (? IS NULL OR p.ID_TipoPrenda = ?)
            AND (? IS NULL OR p.ID_Marca = ?)
            AND (? IS NULL OR p.ID_Material = ?)
            AND (? IS NULL OR p.ID_Seccion = ?)
            AND (? IS NULL OR p.ID_Genero = ?)
            AND (? IS NULL OR p.ID_Talla = ?)
        ORDER BY p.Nombre;
        """
        params = [
            filtroNombre, filtroNombre,
            idTipo, idTipo,
            idMarca, idMarca,
            idMaterial, idMaterial,
            idSeccion, idSeccion,
            idGenero, idGenero,
            idTalla, idTalla
        ]
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute(sql, params)
                rows = cur.fetchall()
                self.products.clear()
                for r in rows:
                    pid = int(r[0])
                    nombre = str(r[1]) if r[1] is not None else ""
                    precio = float(r[2]) if r[2] is not None else 0.0
                    tipo = str(r[5]) if r[5] is not None else ""
                    marca = str(r[7]) if r[7] is not None else ""
                    talla = str(r[15]) if r[15] is not None else ""
                    prod = {"id": pid, "nombre": nombre, "precio": precio, "tipo": tipo, "marca": marca, "talla": talla,
                            "descripcion": ""}
                    self.products.append(prod)
        except Exception as e:
            print("Error load_prendas:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudieron cargar las prendas. Revisa la consola.")

    def _render_cards(self):
        for w in self.cards_area.frame.winfo_children():
            w.destroy()
        col = 0; row = 0
        padx = 12; pady = 12
        for prod in self.products:
            card = tk.Frame(self.cards_area.frame, bg=PANEL, relief="ridge", bd=1, padx=8, pady=8)
            card.grid(row=row, column=col, padx=padx, pady=pady, sticky="n")
            tk.Label(card, text=prod["nombre"], font=("Segoe UI", 10, "bold"), bg=PANEL, wraplength=200, justify="left").pack(anchor="w")
            tk.Label(card, text=f"{prod['marca']} • {prod['tipo']} • {prod['talla']}", font=FONT_SMALL, bg=PANEL).pack(anchor="w", pady=(4,0))
            tk.Label(card, text=f"${prod['precio']:,.2f}", font=("Segoe UI", 11, "bold"), bg=PANEL).pack(anchor="w", pady=(6,6))
            btn_row = tk.Frame(card, bg=PANEL)
            btn_row.pack(fill="x")
            tk.Button(btn_row, text="Agregar al carrito", bg=ACCENT, fg="white",
                      command=lambda p=prod: self._add_to_cart(p)).pack(side="left", expand=True, fill="x")
            tk.Button(btn_row, text="Detalles", command=lambda p=prod: self._show_detail(p)).pack(side="left", padx=(6,0))
            col += 1
            if col >= self.cols:
                col = 0
                row += 1

    def _show_detail(self, prod):
        d = tk.Toplevel(self)
        d.title(prod["nombre"])
        d.geometry("420x260")
        tk.Label(d, text=prod["nombre"], font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=12, pady=8)
        tk.Label(d, text=f"{prod['marca']} • {prod['tipo']} • {prod['talla']}", font=FONT_SMALL).pack(anchor="w", padx=12)
        tk.Label(d, text=f"Precio: ${prod['precio']:,.2f}", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=8)
        tk.Label(d, text=prod.get("descripcion",""), wraplength=380, justify="left").pack(anchor="w", padx=12, pady=(8,12))
        tk.Button(d, text="Agregar al carrito", bg=ACCENT, fg="white", command=lambda: [self._add_to_cart(prod), d.destroy()]).pack(pady=8)

    # ---------------- Cart ----------------
    def _add_to_cart(self, prod):
        pid = prod["id"]
        if pid in self.cart:
            self.cart[pid]["qty"] += 1
        else:
            self.cart[pid] = {"prod": prod, "qty": 1}
        self._refresh_cart_ui()
        messagebox.showinfo("Agregado", f"{prod['nombre']} agregado al carrito.")

    def _remove_selected_cart(self):
        sel = self.tree_cart.selection()
        if not sel: return
        for s in sel:
            vals = self.tree_cart.item(s)["values"]
            name = vals[0]
            pid = None
            for k,v in self.cart.items():
                if v["prod"]["nombre"] == name:
                    pid = k; break
            if pid: del self.cart[pid]
            self.tree_cart.delete(s)
        self._refresh_cart_ui()

    def clear_cart(self):
        self.cart.clear()
        self._refresh_cart_ui()

    def _refresh_cart_ui(self):
        for i in self.tree_cart.get_children(): self.tree_cart.delete(i)
        total = 0.0
        for pid, item in self.cart.items():
            p = item["prod"]; q = item["qty"]
            sub = p["precio"] * q
            self.tree_cart.insert("", "end", values=(p["nombre"], q, f"${sub:,.2f}"))
            total += sub
        self.lbl_total.config(text=f"Total: ${total:,.2f}")

    # ---------------- Payment & ticket ----------------
    def _ask_payment_type(self):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                cur.execute("SELECT ID_TipoPago, Nombre FROM TIPOPAGO ORDER BY ID_TipoPago;")
                rows = cur.fetchall()
                options = [(int(r[0]), str(r[1])) for r in rows]
        except Exception as e:
            print("Error cargando tipos de pago:", e)
            messagebox.showerror("Error", "No se pudieron cargar los tipos de pago.")
            return None
        if not options:
            messagebox.showerror("Error", "No hay métodos de pago disponibles.")
            return None
        dlg = tk.Toplevel(self)
        dlg.title("Seleccionar tipo de pago")
        dlg.geometry("360x140"); dlg.transient(self); dlg.grab_set()
        tk.Label(dlg, text="Seleccione el método de pago:", pady=8).pack()
        cmb = ttk.Combobox(dlg, values=[o[1] for o in options], state="readonly", width=40); cmb.pack(pady=6); cmb.current(0)
        selection = {"id": None, "name": None, "ok": False}
        def on_ok():
            idx = cmb.current()
            selection["id"] = options[idx][0]; selection["name"] = options[idx][1]; selection["ok"] = True; dlg.destroy()
        tk.Frame(dlg).pack(fill="x", pady=8)
        tk.Button(dlg, text="Aceptar", command=on_ok).pack(side="right", padx=8, pady=8)
        tk.Button(dlg, text="Cancelar", command=dlg.destroy).pack(side="right", pady=8)
        self.wait_window(dlg)
        return selection if selection["ok"] else None

    def _on_pay(self):
        if not self.cart:
            messagebox.showinfo("Carrito vacío", "Agrega productos antes de pagar.")
            return
        pago = self._ask_payment_type()
        if not pago:
            return
        items = []
        total = 0.0
        for pid, it in self.cart.items():
            p = it["prod"]; q = it["qty"]; sub = p["precio"] * q
            items.append((pid, p["nombre"], q, p["precio"], sub)); total += sub
        resumen = "\n".join([f"{n} x{q} -> ${s:,.2f}" for (_, n, q, _, s) in items])
        if not messagebox.askyesno("Confirmar compra", f"Resumen:\n{resumen}\n\nTotal: ${total:,.2f}\n\n¿Confirmar compra?"): return

        try:
            conn = self._get_conn(); conn.autocommit = False
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(ID_Venta),0)+1 FROM VENTA;"); newVentaId = int(cur.fetchone()[0])
            fecha = datetime.now(); idTienda = 1; tipoPago = pago["id"]; canalVenta = 2
            cur.execute("INSERT INTO VENTA (ID_Venta, Fecha, MontoTotal, ID_TipoPago, ID_CanalVenta, ID_Tienda) VALUES (?,?,?,?,?,?);",
                        newVentaId, fecha, total, tipoPago, canalVenta, idTienda)
            for pid, nombre, qty, pu, sub in items:
                cur.execute("SELECT ISNULL(MAX(ID_DetalleVenta),0)+1 FROM DETALLE_VENTA;"); newDetId = int(cur.fetchone()[0])
                cur.execute("INSERT INTO DETALLE_VENTA (ID_DetalleVenta, ID_Venta, ID_Prenda, ID_Promocion, Cantidad, PrecioUnitarioVenta) VALUES (?,?,?,?,?,?);",
                            newDetId, newVentaId, pid, None, qty, pu)
                remaining = qty
                while remaining > 0:
                    cur.execute("SELECT TOP 1 ID_Inventario, Cantidad, ID_Almacen FROM INVENTARIO WHERE ID_Prenda = ? AND Cantidad > 0 ORDER BY ID_Inventario;", pid)
                    row = cur.fetchone()
                    if not row:
                        raise Exception(f"Inventario insuficiente para prenda {pid} (faltan {remaining}).")
                    idInv = int(row[0]); qtyAvailable = int(row[1]); almacenOrigen = int(row[2]) if row[2] is not None else None
                    take = min(remaining, qtyAvailable)
                    cur.execute("UPDATE INVENTARIO SET Cantidad = Cantidad - ? WHERE ID_Inventario = ?;", take, idInv)
                    cur.execute("INSERT INTO MOVIMIENTO_INVENTARIO (ID_MovimientoInventario, ID_Prenda, ID_AlmacenOrigen, ID_AlmacenDestino, FechaHora, Tipo) VALUES ((SELECT ISNULL(MAX(ID_MovimientoInventario),0)+1 FROM MOVIMIENTO_INVENTARIO),?,?,?,?,?);",
                                pid, almacenOrigen, None, datetime.now(), "SalidaVenta")
                    remaining -= take
            earned = int(total // 10)
            if self.cliente_id and self.cliente_id > 0:
                cur.execute("UPDATE CLIENTE SET Puntos = ISNULL(Puntos,0)+? WHERE ID_Cliente = ?;", earned, self.cliente_id)
            conn.commit(); conn.close()

            # generar ticket
            folio = datetime.now().strftime("%Y%m%d%H%M%S")
            folder = os.path.join(os.path.expanduser("~"), "Documents", "TicketsERP")
            os.makedirs(folder, exist_ok=True)
            txtPath = os.path.join(folder, f"Ticket_{folio}.txt")
            with open(txtPath, "w", encoding="utf-8") as f:
                f.write("======== TICKET DE COMPRA ========\n")
                f.write(f"Folio: {folio}\n")
                f.write(f"Fecha: {fecha.strftime('%Y-%m-%d %H:%M')}\n")
                f.write(f"Tienda: {SHOP_NAME}\n")
                f.write(f"Dirección: {SHOP_ADDRESS}\n")
                f.write(f"Cliente: {self.cliente_nombre}\n")
                f.write("----------------------------------\n")
                f.write(f"{'Producto':30} {'Cant':>5} {'P.U.':>10} {'Sub':>10}\n")
                f.write("----------------------------------\n")
                for _, n, q, pu, s in items:
                    prod_name = (n[:28] + "..") if len(n) > 30 else n.ljust(30)
                    f.write(f"{prod_name} {str(q):>5} {f'${pu:,.2f}':>10} {f'${s:,.2f}':>10}\n")
                f.write("----------------------------------\n")
                f.write(f"TOTAL: ${total:,.2f}\n")
                f.write("----------------------------------\n")
                f.write(f"Pago: {pago['name']}\n")
                f.write("Gracias por tu compra :)\n")
            try: os.startfile(txtPath)
            except Exception: pass

            messagebox.showinfo("Éxito", f"Compra registrada (ID {newVentaId}). Puntos ganados: {earned}")
            self.cart.clear(); self._refresh_cart_ui()
        except Exception as ex:
            try: conn.rollback(); conn.close()
            except Exception: pass
            print("Error checkout:", ex); traceback.print_exc()
            messagebox.showerror("Error", "Error al procesar la compra. Revisa la consola.")

    def _open_tickets_folder(self):
        folder = os.path.join(os.path.expanduser("~"), "Documents", "TicketsERP")
        try:
            os.startfile(folder)
        except Exception:
            messagebox.showinfo("Tickets", f"Los tickets se guardan en: {folder}")

    # ---------------- Devoluciones ----------------
    def _open_cart_return(self):
        win = tk.Toplevel(self)
        win.title("Carrito - Devoluciones")
        win.geometry("720x420")
        tree = ttk.Treeview(win, columns=("id","nombre","precio","qty","subtotal"), show="headings", selectmode="extended")
        tree.heading("id", text="ID"); tree.heading("nombre", text="Producto"); tree.heading("precio", text="Precio")
        tree.heading("qty", text="Cantidad"); tree.heading("subtotal", text="Subtotal")
        tree.column("id", width=0, stretch=False); tree.column("nombre", width=320); tree.column("precio", width=80, anchor="e")
        tree.column("qty", width=80, anchor="center"); tree.column("subtotal", width=120, anchor="e")
        tree.pack(fill="both", expand=True, padx=12, pady=12)
        for pid,item in self.cart.items():
            p = item["prod"]; q = item["qty"]; tree.insert("", "end", iid=str(pid), values=(pid, p["nombre"], f"${p['precio']:,.2f}", q, f"${p['precio']*q:,.2f}"))
        btnf = tk.Frame(win); btnf.pack(fill="x")
        tk.Button(btnf, text="Eliminar seleccionado", command=lambda: self._remove_selected_from_cart_tree(tree)).pack(side="left", padx=6)
        tk.Button(btnf, text="Devolver seleccionado", bg=BADGE, fg="white", command=lambda: [self.on_devolver_clicked(tree), win.destroy()]).pack(side="right", padx=6)
        win.transient(self); win.grab_set(); return win

    def _remove_selected_from_cart_tree(self, tree):
        sel = tree.selection()
        if not sel: return
        for s in sel:
            vals = tree.item(s)["values"]; pid = int(vals[0])
            if pid in self.cart: del self.cart[pid]
            tree.delete(s)
        self._refresh_cart_ui()

    def on_devolver_clicked(self, cart_tree):
        sel = cart_tree.selection()
        if not sel:
            messagebox.showwarning("Atención", "Selecciona al menos un artículo en el carrito.")
            return
        idx = self.cmbMotivo.current()
        motivo_id, motivo_desc = self.motivos[idx] if 0 <= idx < len(self.motivos) else (0, "")
        if motivo_id == 0:
            messagebox.showwarning("Atención", "Selecciona un motivo antes de devolver.")
            return
        items = []
        for s in sel:
            vals = cart_tree.item(s)["values"]; pid = int(vals[0])
            try: qty = int(vals[3])
            except Exception: qty = 1
            pu = self.cart[pid]["prod"]["precio"] if pid in self.cart else 0.0
            if qty <= 0: continue
            items.append((pid, qty, pu))
        if not items:
            messagebox.showwarning("Atención", "No se encontraron artículos válidos seleccionados.")
            return
        totalReembolso = sum(q * pu for (_, q, pu) in items)
        if not messagebox.askyesno("Confirmar devolución", f"Confirmar devolución por ${totalReembolso:,.2f}?"): return
        try:
            conn = self._get_conn(); conn.autocommit = False; cur = conn.cursor()
            idCliente = self.cliente_id if self.cliente_id and self.cliente_id > 0 else None
            nombreCliente = "(Invitado)"
            if idCliente:
                cur.execute("SELECT Nombre FROM CLIENTE WHERE ID_Cliente = ?;", idCliente)
                rr = cur.fetchone(); nombreCliente = str(rr[0]) if rr and rr[0] else nombreCliente
            cur.execute("SELECT ISNULL(MAX(ID_Devolucion),0)+1 FROM DEVOLUCION;"); newDevolId = int(cur.fetchone()[0])
            cur.execute("INSERT INTO DEVOLUCION (ID_Devolucion, ID_VentaOriginal, FechaDevolucion, MontoReembolsado) VALUES (?,?,?,?);",
                        newDevolId, None, datetime.now(), totalReembolso)
            for pid, cant, pu in items:
                cur.execute("SELECT ISNULL(MAX(ID_DetalleDevolucion),0)+1 FROM DETALLE_DEVOLUCION;"); newDetId = int(cur.fetchone()[0])
                cur.execute("INSERT INTO DETALLE_DEVOLUCION (ID_DetalleDevolucion, ID_Devolucion, ID_Prenda, ID_Motivo, CantidadDevuelta) VALUES (?,?,?,?,?);",
                            newDetId, newDevolId, pid, motivo_id, cant)
                cur.execute("SELECT Nombre FROM PRENDA WHERE ID_Prenda = ?;", pid); rp = cur.fetchone(); nombrePrenda = str(rp[0]) if rp and rp[0] else ""
                cur.execute("INSERT INTO DEVOLUCIONES (FechaDevolucion, ID_Cliente, NombreCliente, ID_Prenda, NombrePrenda, CantidadDevuelta, MontoReembolsado, ID_Motivo, DescripcionMotivo) VALUES (?,?,?,?,?,?,?,?,?);",
                            datetime.now(), idCliente if idCliente else None, nombreCliente, pid, nombrePrenda, cant, cant * pu, motivo_id, motivo_desc)
                cur.execute("SELECT TOP 1 ID_Inventario FROM INVENTARIO WHERE ID_Prenda = ? ORDER BY ID_Inventario;", pid); invrow = cur.fetchone()
                idInv = int(invrow[0]) if invrow and invrow[0] is not None else 0
                if idInv > 0:
                    cur.execute("UPDATE INVENTARIO SET Cantidad = Cantidad + ? WHERE ID_Inventario = ?;", cant, idInv)
                    cur.execute("INSERT INTO MOVIMIENTO_INVENTARIO (ID_MovimientoInventario, ID_Prenda, ID_AlmacenOrigen, ID_AlmacenDestino, FechaHora, Tipo) VALUES ((SELECT ISNULL(MAX(ID_MovimientoInventario),0)+1 FROM MOVIMIENTO_INVENTARIO),?,?,?,?,?);",
                                pid, None, None, datetime.now(), "Devolucion")
            conn.commit(); conn.close()
            for s in sel:
                vals = cart_tree.item(s)["values"]; pid = int(vals[0])
                if pid in self.cart: del self.cart[pid]
                cart_tree.delete(s)
            self._refresh_cart_ui()
            messagebox.showinfo("Devolución procesada", f"Devolución procesada. Total reembolsado: ${totalReembolso:,.2f}")
        except Exception as ex:
            try: conn.rollback(); conn.close()
            except Exception: pass
            print("Error al procesar devolución:", ex); traceback.print_exc()
            messagebox.showerror("Error", "Error al procesar la devolución. Revisa la consola.")

    # ---------------- Misc ----------------
    def on_close(self):
        try: self.master.deiconify()
        except Exception: pass
        self.destroy()

# ---------------- EmpleadoLogin ----------------
class EmpleadoLogin(tk.Toplevel):
    def __init__(self, master, auth_mgr: AuthManager, on_success):
        super().__init__(master)
        self.transient(master); self.grab_set()
        self.auth_mgr = auth_mgr; self.on_success = on_success
        self.title("Empleado - Login"); self.geometry("420x240"); self.configure(bg=BG)
        frame = tk.Frame(self, bg=BG, padx=12, pady=12); frame.pack(fill="both", expand=True)
        tk.Label(frame, text="Ingreso Empleado", fg=TEXT, bg=BG, font=("Segoe UI",12,"bold")).grid(row=0, column=0, columnspan=2, pady=(0,8))
        tk.Label(frame, text="Email:", fg=TEXT, bg=BG).grid(row=1, column=0, sticky="e")
        self.entEmail = tk.Entry(frame, width=36); self.entEmail.grid(row=1, column=1, pady=6)
        tk.Label(frame, text="Contraseña:", fg=TEXT, bg=BG).grid(row=2, column=0, sticky="e")
        self.entPwd = tk.Entry(frame, show="*", width=36); self.entPwd.grid(row=2, column=1, pady=6)
        self.btnIngresar = tk.Button(frame, text="Ingresar", bg=ACCENT, fg="white", command=self._on_ingresar); self.btnIngresar.grid(row=3, column=1, sticky="e", pady=12)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_ingresar(self):
        self.btnIngresar.config(state="disabled")
        email = self.entEmail.get().strip(); pwd = self.entPwd.get() or ""
        if not email or not pwd:
            messagebox.showwarning("Datos faltantes", "Introduce email y contraseña.")
            self.btnIngresar.config(state="normal"); return
        ok, emp_id, nombre, roles = self.auth_mgr.authenticate_employee(email, pwd)
        if ok:
            self.destroy(); self.on_success(emp_id, nombre, roles)
        else:
            messagebox.showerror("Acceso denegado", "Email o contraseña incorrecta."); self.btnIngresar.config(state="normal")

    def _on_close(self): self.destroy()

# ---------------- MainApp with groupboxes (no invitado) ----------------
class MainApp:
    def __init__(self):
        self.root = tk.Tk(); self.root.title("CLOTHINGeRP - Inicio"); self.root.geometry("1200x760"); self.root.configure(bg=BG)
        self.auth = AuthManager(CONN_STRING); self._build_main(); self.root.mainloop()

    def _build_main(self):
        container = tk.Frame(self.root, bg=BG, padx=12, pady=12); container.pack(fill="both", expand=True)
        left_box = ttk.LabelFrame(container, text="CLOTHINGeRP", padding=12); left_box.pack(side="left", fill="both", expand=True, padx=(0,6), pady=6)
        right_box = ttk.LabelFrame(container, text="SystemERP", padding=12); right_box.pack(side="right", fill="y", ipadx=40, padx=(6,0), pady=6)

        # CLIENTE login (mandatory)
        tk.Label(left_box, text="Cliente", font=FONT_NORMAL).pack(anchor="nw")
        tk.Label(left_box, text="Email:", font=FONT_SMALL).pack(anchor="nw", pady=(8,0))
        self.ent_client_email = tk.Entry(left_box, width=36); self.ent_client_email.pack(anchor="nw")
        tk.Label(left_box, text="Contraseña:", font=FONT_SMALL).pack(anchor="nw", pady=(6,0))
        self.ent_client_pwd = tk.Entry(left_box, show="*", width=36); self.ent_client_pwd.pack(anchor="nw")
        tk.Button(left_box, text="Entrar a la Tienda", bg=ACCENT, fg="white", width=20, command=self._client_login).pack(anchor="nw", pady=12)

        # SystemERP
        tk.Label(right_box, text="Área administrativa", font=FONT_NORMAL).pack(anchor="n", pady=(8,4))
        tk.Label(right_box, text="Accede con credenciales de empleado", font=FONT_SMALL).pack(anchor="n", pady=(0,8))
        tk.Button(right_box, text="Entrar a SystemERP", bg="#6BBF7E", fg="white", width=20, command=self._open_emp_login).pack(anchor="n", pady=(12,8))

    def _client_login(self):
        email = self.ent_client_email.get().strip(); pwd = self.ent_client_pwd.get() or ""
        if not email or not pwd:
            messagebox.showwarning("Datos incompletos", "Por favor ingresa email y contraseña de cliente.")
            return
        ok, cid, nombre = self.auth.authenticate_client(email, pwd)
        if ok:
            self.root.withdraw(); TiendaOnline(self.root, cid, nombre)
        else:
            messagebox.showerror("Error login", "Email o contraseña incorrectos.")

    def _open_emp_login(self):
        def on_success(emp_id, emp_name, roles):
            SystemERPWindow(self.root, emp_id, emp_name, roles)
        EmpleadoLogin(self.root, self.auth, on_success)

# ---------------- run ----------------
if __name__ == "__main__":
    try:
        MainApp()
    except Exception as e:
        print("Error iniciando app:", e)
        traceback.print_exc()



