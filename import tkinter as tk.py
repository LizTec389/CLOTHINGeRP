import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import pyodbc
import hashlib
import os
import json
import csv
import traceback
from datetime import datetime

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except Exception:
    PIL_AVAILABLE = False

CONN_STRING = (
    "Driver={ODBC Driver 17 for SQL Server};"
    "Server=LIZETH;"
    "Database=CLOTHINGeRP;"
    "Trusted_Connection=Yes;"
    "TrustServerCertificate=Yes;"
)

BG = "#FAF8FF"
BANNER = "#6F42C1"
CARD = "#FFFFFF"
ACCENT = "#F3E8FF"
FONT_TITLE = ("Segoe UI", 16, "bold")
FONT_NORMAL = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)

class Password:
    @staticmethod
    def hash_password(p):
        return hashlib.sha256(p.encode("utf-8")).hexdigest()
    @staticmethod
    def verify(p, stored):
        return Password.hash_password(p).lower() == str(stored).lower()

class AuthManager:
    def __init__(self, conn):
        self.conn_string = conn
    def _get_conn(self):
        return pyodbc.connect(self.conn_string, timeout=5)
    def authenticate_client(self, email, password):
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                sql = "SELECT ID_Cliente, Nombre, PasswordHash FROM CLIENTE WHERE Email = ?"
                cur.execute(sql, email.strip())
                row = cur.fetchone()
                if not row:
                    return False, -1, None
                cliente_id, nombre, stored = row[0], row[1], row[2]
                if isinstance(stored, (bytes, bytearray)):
                    stored = stored.hex()
                ok = Password.verify(password, stored)
                return ok, (cliente_id if ok else -1), (nombre if ok else None)
        except Exception as e:
            print("ERROR AUTH:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No fue posible conectar a la base de datos. Revisa la consola.")
            return False, -1, None

class Tienda(tk.Toplevel):
    def __init__(self, master, cliente_id, cliente_nombre, conn_string):
        super().__init__(master)
        self.master = master
        self.conn_string = conn_string
        self.cliente_id = cliente_id
        self.cliente_nombre = cliente_nombre or "Cliente"
        self.title("Tienda - CLOTHINGeRP")
        self.geometry("1100x700")
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.products = []
        self.selected = None
        self.cart = {}
        self.photo_cache = {}
        self._build_banner()
        self._build_filters()
        self._build_main()
        self._build_cart_area()
        self.load_filters()
        self.refresh_prendas()

    def _get_conn(self):
        return pyodbc.connect(self.conn_string, timeout=5)

    def _build_banner(self):
        banner = tk.Frame(self, bg=BANNER, height=80)
        banner.pack(fill="x")
        tk.Label(banner, text="CLOTHINGeRP - Tienda", bg=BANNER, fg="white", font=FONT_TITLE).place(x=20, y=20)
        tk.Label(banner, text=f"Bienvenido, {self.cliente_nombre}", bg=BANNER, fg="white", font=FONT_NORMAL).place(x=880, y=26)

    def _build_filters(self):
        f = tk.Frame(self, bg=BG, pady=6)
        f.pack(fill="x", padx=12)
        tk.Label(f, text="Buscar:", bg=BG).pack(side="left")
        self.txtSearch = tk.Entry(f, width=30)
        self.txtSearch.pack(side="left", padx=6)
        self.txtSearch.bind("<KeyRelease>", lambda e: self.refresh_prendas())
        self.cmbTipo = ttk.Combobox(f, width=18)
        self.cmbTipo.pack(side="left", padx=6)
        self.cmbMarca = ttk.Combobox(f, width=18)
        self.cmbMarca.pack(side="left", padx=6)
        self.cmbMaterial = ttk.Combobox(f, width=18)
        self.cmbMaterial.pack(side="left", padx=6)
        self.cmbSeccion = ttk.Combobox(f, width=18)
        self.cmbSeccion.pack(side="left", padx=6)
        self.cmbGenero = ttk.Combobox(f, width=12)
        self.cmbGenero.pack(side="left", padx=6)
        self.cmbTalla = ttk.Combobox(f, width=10)
        self.cmbTalla.pack(side="left", padx=6)
        for cb in [self.cmbTipo, self.cmbMarca, self.cmbMaterial, self.cmbSeccion, self.cmbGenero, self.cmbTalla]:
            cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_prendas())

    def _build_main(self):
        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True, padx=12, pady=6)
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        cols = ("ID_Prenda", "Nombre", "PrecioVenta", "TipoPrenda", "Marca", "Material", "Seccion", "Genero", "Talla")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", height=20)
        headings = ["ID", "Nombre", "Precio", "Tipo", "Marca", "Material", "Sección", "Género", "Talla"]
        widths = [0, 220, 80, 110, 100, 100, 100, 80, 60]
        for c, h, w in zip(cols, headings, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.tree.pack(fill="both", expand=True)
        right = tk.Frame(main, bg=BG, width=360)
        right.pack(side="right", fill="y", padx=(12, 0))
        self.detail_frame = tk.Frame(right, bg=CARD, padx=12, pady=12, relief="groove")
        self.detail_frame.pack(fill="both", expand=True)
        self.img_label = tk.Label(self.detail_frame, text="(sin imagen)", bg=CARD)
        self.img_label.pack(pady=(6, 8))
        self.lblName = tk.Label(self.detail_frame, text="Selecciona un producto", font=("Segoe UI", 12, "bold"), bg=CARD, wraplength=320, justify="left")
        self.lblName.pack(anchor="w")
        self.lblDesc = tk.Label(self.detail_frame, text="", font=FONT_SMALL, bg=CARD, wraplength=320, justify="left")
        self.lblDesc.pack(anchor="w", pady=(6, 8))
        self.lblPrice = tk.Label(self.detail_frame, text="", font=("Segoe UI", 12, "bold"), bg=CARD)
        self.lblPrice.pack(anchor="w", pady=(6, 8))
        qtyf = tk.Frame(self.detail_frame, bg=CARD)
        qtyf.pack(anchor="w", pady=(6, 6))
        tk.Label(qtyf, text="Cantidad:", bg=CARD).pack(side="left")
        self.nudQty = tk.Spinbox(qtyf, from_=1, to=99, width=5)
        self.nudQty.pack(side="left", padx=6)
        self.btnAdd = tk.Button(self.detail_frame, text="Agregar al carrito", bg=BANNER, fg="white", command=self.btn_add_to_cart)
        self.btnAdd.pack(pady=(10, 0))

    def _build_cart_area(self):
        bottom = tk.Frame(self, bg=ACCENT, height=90)
        bottom.pack(fill="x", side="bottom")
        self.lblItemsCount = tk.Label(bottom, text="0", bg=ACCENT)
        self.lblItemsCount.pack(side="left", padx=12)
        self.lblCartTotal = tk.Label(bottom, text="$0.00", bg=ACCENT, font=("Segoe UI", 12, "bold"))
        self.lblCartTotal.pack(side="left")
        tk.Button(bottom, text="Ver carrito", command=self.open_cart_window).pack(side="right", padx=12, pady=12)
        tk.Button(bottom, text="Vaciar carrito", command=self.clear_cart).pack(side="right", padx=6, pady=12)
        tk.Button(bottom, text="Procesar compra", command=self.perform_checkout).pack(side="right", padx=6, pady=12)

    def load_filters(self):
        def load(query, combobox):
            try:
                with self._get_conn() as conn:
                    cur = conn.cursor()
                    cur.execute(query)
                    rows = cur.fetchall()
                    items = [("", "(Todos)")]
                    for r in rows:
                        items.append((str(r[0]), str(r[1])))
                    combobox["values"] = [it[1] for it in items]
                    combobox._mapping = {it[1]: it[0] for it in items}
                    combobox.set("(Todos)")
            except Exception as e:
                print("Error load_filters", e)
        load("SELECT ID_TipoPrenda, Nombre FROM TIPOPRENDA ORDER BY Nombre", self.cmbTipo)
        load("SELECT ID_Marca, Nombre FROM MARCA ORDER BY Nombre", self.cmbMarca)
        load("SELECT ID_Material, Nombre FROM MATERIAL ORDER BY Nombre", self.cmbMaterial)
        load("SELECT ID_Seccion, Nombre FROM SECCION ORDER BY Nombre", self.cmbSeccion)
        load("SELECT ID_Genero, Nombre FROM GENERO ORDER BY ID_Genero", self.cmbGenero)
        load("SELECT ID_Talla, Nombre FROM TALLA ORDER BY ID_Talla", self.cmbTalla)

    def refresh_prendas(self):
        filtro = self.txtSearch.get().strip() if hasattr(self, "txtSearch") else ""
        tipo = self._combobox_value(self.cmbTipo)
        marca = self._combobox_value(self.cmbMarca)
        material = self._combobox_value(self.cmbMaterial)
        seccion = self._combobox_value(self.cmbSeccion)
        genero = self._combobox_value(self.cmbGenero)
        talla = self._combobox_value(self.cmbTalla)
        self.load_prendas(filtro, tipo, marca, material, seccion, genero, talla)

    def _combobox_value(self, cb):
        if not cb or not hasattr(cb, "_mapping"):
            return None
        v = cb.get()
        if not v or v == "(Todos)":
            return None
        return cb._mapping.get(v)

    def load_prendas(self, filtroNombre="", idTipoPrenda=None, idMarca=None, idMaterial=None, idSeccion=None, idGenero=None, idTalla=None):
        sql = """
        SELECT p.ID_Prenda, p.Nombre, p.PrecioVenta, p.Costo,
               p.ID_TipoPrenda, tp.Nombre AS TipoPrenda,
               p.ID_Marca, m.Nombre AS Marca,
               p.ID_Material, mat.Nombre AS Material,
               p.ID_Seccion, s.Nombre AS Seccion,
               p.ID_Genero, g.Nombre AS Genero,
               p.ID_Talla, t.Nombre AS Talla,
               p.Descripcion, p.RutaImagen, p.Stock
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
        try:
            with self._get_conn() as conn:
                cur = conn.cursor()
                params = [filtroNombre, filtroNombre,
                          idTipoPrenda, idTipoPrenda,
                          idMarca, idMarca,
                          idMaterial, idMaterial,
                          idSeccion, idSeccion,
                          idGenero, idGenero,
                          idTalla, idTalla]
                cur.execute(sql, params)
                rows = cur.fetchall()
                for i in self.tree.get_children():
                    self.tree.delete(i)
                self.products.clear()
                for r in rows:
                    pid = int(r.ID_Prenda)
                    nombre = str(r.Nombre)
                    precio = float(r.PrecioVenta) if r.PrecioVenta is not None else 0.0
                    tipo = str(r.TipoPrenda) if r.TipoPrenda is not None else ""
                    marca = str(r.Marca) if r.Marca is not None else ""
                    material = str(r.Material) if r.Material is not None else ""
                    seccion = str(r.Seccion) if r.Seccion is not None else ""
                    genero = str(r.Genero) if r.Genero is not None else ""
                    talla = str(r.Talla) if r.Talla is not None else ""
                    desc = str(r.Descripcion) if hasattr(r, "Descripcion") and r.Descripcion is not None else ""
                    ruta = str(r.RutaImagen) if hasattr(r, "RutaImagen") and r.RutaImagen is not None else None
                    stock = int(r.Stock) if hasattr(r, "Stock") and r.Stock is not None else 0
                    prod = {
                        "id": pid,
                        "nombre": nombre,
                        "precio": precio,
                        "tipo": tipo,
                        "marca": marca,
                        "material": material,
                        "seccion": seccion,
                        "genero": genero,
                        "talla": talla,
                        "descripcion": desc,
                        "ruta": ruta,
                        "stock": stock,
                    }
                    self.products.append(prod)
                    self.tree.insert("", "end", iid=str(pid), values=(pid, nombre, f"${precio:,.2f}", tipo, marca, material, seccion, genero, talla))
        except Exception as e:
            print("Error load_prendas:", e)
            traceback.print_exc()
            messagebox.showerror("Error", "No se pudieron cargar las prendas. Revisa la consola.")

    def on_tree_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        pid = int(sel[0])
        prod = next((p for p in self.products if p["id"] == pid), None)
        if not prod:
            return
        self.selected = prod
        self.show_product_detail(prod)

    def show_product_detail(self, p):
        self.lblName.config(text=p["nombre"])
        self.lblDesc.config(text=p.get("descripcion", ""))
        self.lblPrice.config(text=f"Precio: ${p['precio']:,.2f}")
        ruta = p.get("ruta")
        if ruta and PIL_AVAILABLE and os.path.exists(ruta):
            try:
                img = Image.open(ruta)
                img.thumbnail((320, 200))
                photo = ImageTk.PhotoImage(img)
                self.photo_cache["current"] = photo
                self.img_label.config(image=photo, text="")
            except Exception as e:
                print("img error", e)
                self.img_label.config(image="", text="(imagen inválida)")
        else:
            self.img_label.config(image="", text="(sin imagen)")

    def btn_add_to_cart(self):
        if not self.selected:
            messagebox.showwarning("Selecciona", "Selecciona una prenda primero.")
            return
        try:
            qty = int(self.nudQty.get())
        except Exception:
            qty = 1
        pid = self.selected["id"]
        if pid in self.cart:
            self.cart[pid]["qty"] += qty
        else:
            self.cart[pid] = {"prod": self.selected, "qty": qty}
        self.update_cart_ui()
        messagebox.showinfo("Agregado", f"{self.selected['nombre']} x{qty} agregado al carrito.")

    def update_cart_ui(self):
        total_items = sum(i["qty"] for i in self.cart.values())
        total_price = sum(i["qty"] * i["prod"]["precio"] for i in self.cart.values())
        self.lblItemsCount.config(text=str(total_items))
        self.lblCartTotal.config(text=f"${total_price:,.2f}")

    def clear_cart(self):
        self.cart.clear()
        self.update_cart_ui()

    def open_cart_window(self):
        win = tk.Toplevel(self)
        win.title("Carrito")
        win.geometry("600x400")
        tree = ttk.Treeview(win, columns=("nombre", "precio", "qty", "subtotal"), show="headings")
        tree.heading("nombre", text="Producto")
        tree.heading("precio", text="Precio")
        tree.heading("qty", text="Cantidad")
        tree.heading("subtotal", text="Subtotal")
        tree.column("nombre", width=240)
        tree.column("precio", width=80, anchor="e")
        tree.column("qty", width=80, anchor="center")
        tree.column("subtotal", width=100, anchor="e")
        tree.pack(fill="both", expand=True, padx=12, pady=12)
        for pid, item in self.cart.items():
            p = item["prod"]
            qty = item["qty"]
            tree.insert("", "end", values=(p["nombre"], f"${p['precio']:,.2f}", qty, f"${p['precio']*qty:,.2f}"))
        btnf = tk.Frame(win)
        btnf.pack(fill="x")
        tk.Button(btnf, text="Eliminar seleccionado", command=lambda: self._remove_selected_from_cart(tree)).pack(side="left", padx=6)
        tk.Button(btnf, text="Finalizar compra", command=lambda: [win.destroy(), self.perform_checkout()]).pack(side="right", padx=6)

    def _remove_selected_from_cart(self, tree):
        sel = tree.selection()
        if not sel:
            return
        vals = tree.item(sel[0])["values"]
        nombre = vals[0]
        pid = next((k for k, v in self.cart.items() if v["prod"]["nombre"] == nombre), None)
        if pid:
            del self.cart[pid]
            tree.delete(sel[0])
            self.update_cart_ui()

    def perform_checkout(self):
        if not self.cart:
            messagebox.showinfo("Carrito vacío", "El carrito está vacío.")
            return
        items = []
        total = 0.0
        for pid, it in self.cart.items():
            p = it["prod"]
            q = it["qty"]
            sub = q * p["precio"]
            items.append((pid, p["nombre"], q, p["precio"], sub))
            total += sub
        resumen = "\n".join([f"{n} x{q} -> ${s:,.2f}" for (_, n, q, _, s) in items])
        resp = messagebox.askyesno("Confirmar compra", f"Resumen:\n{resumen}\n\nTotal: ${total:,.2f}\n\n¿Confirmar compra?")
        if not resp:
            messagebox.showinfo("Cancelado", "Compra cancelada.")
            return
        try:
            conn = self._get_conn()
            conn.autocommit = False
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(ID_Venta),0)+1 FROM VENTA;")
            newVentaId = int(cur.fetchone()[0])
            fecha = datetime.now()
            idTienda = 1
            tipoPago = 2
            canalVenta = 2
            cur.execute("INSERT INTO VENTA (ID_Venta, Fecha, MontoTotal, ID_TipoPago, ID_CanalVenta, ID_Tienda) VALUES (?,?,?,?,?,?);",
                        newVentaId, fecha, total, tipoPago, canalVenta, idTienda)
            for pid, nombre, qty, pu, sub in items:
                cur.execute("SELECT ISNULL(MAX(ID_DetalleVenta),0)+1 FROM DETALLE_VENTA;")
                newDetId = int(cur.fetchone()[0])
                cur.execute("INSERT INTO DETALLE_VENTA (ID_DetalleVenta, ID_Venta, ID_Prenda, ID_Promocion, Cantidad, PrecioUnitarioVenta) VALUES (?,?,?,?,?,?);",
                            newDetId, newVentaId, pid, None, qty, pu)
                remaining = qty
                while remaining > 0:
                    cur.execute("SELECT TOP 1 ID_Inventario, Cantidad, ID_Almacen FROM INVENTARIO WHERE ID_Prenda = ? AND Cantidad > 0 ORDER BY ID_Inventario;", pid)
                    row = cur.fetchone()
                    if not row:
                        raise Exception(f"Inventario insuficiente para prenda {pid} (faltan {remaining}).")
                    idInv = int(row[0])
                    qtyAvailable = int(row[1])
                    almacenOrigen = int(row[2]) if row[2] is not None else None
                    take = min(remaining, qtyAvailable)
                    cur.execute("UPDATE INVENTARIO SET Cantidad = Cantidad - ? WHERE ID_Inventario = ?;", take, idInv)
                    cur.execute("INSERT INTO MOVIMIENTO_INVENTARIO (ID_MovimientoInventario, ID_Prenda, ID_AlmacenOrigen, ID_AlmacenDestino, FechaHora, Tipo) VALUES ((SELECT ISNULL(MAX(ID_MovimientoInventario),0)+1 FROM MOVIMIENTO_INVENTARIO),?,?,?,?,?);",
                                pid, almacenOrigen, None, datetime.now(), "SalidaVenta")
                    remaining -= take
            earned = int(total // 10)
            if self.cliente_id and self.cliente_id > 0:
                cur.execute("UPDATE CLIENTE SET Puntos = ISNULL(Puntos,0)+? WHERE ID_Cliente = ?;", earned, self.cliente_id)
            conn.commit()
            conn.close()
            folio = datetime.now().strftime("%Y%m%d%H%M%S")
            folder = os.path.join(os.path.expanduser("~"), "Documents", "TicketsERP")
            os.makedirs(folder, exist_ok=True)
            txtPath = os.path.join(folder, f"Ticket_{folio}.txt")
            with open(txtPath, "w", encoding="utf-8") as f:
                f.write("======== TICKET DE COMPRA ========\n")
                f.write(f"Folio: {folio}\n")
                f.write(f"Fecha: {fecha.strftime('%Y-%m-%d %H:%M')}\n")
                f.write(f"Tienda: CLOTHINGeRP\n")
                f.write(f"Cliente: {self.cliente_nombre}\n")
                f.write("----------------------------------\n")
                for pid, n, q, pu, s in items:
                    f.write(f"{n} x{q} -> ${s:,.2f}\n")
                f.write("----------------------------------\n")
                f.write(f"TOTAL: ${total:,.2f}\n")
            csvPath = os.path.join(folder, f"Ticket_{folio}.csv")
            with open(csvPath, "w", newline="", encoding="utf-8") as cf:
                writer = csv.writer(cf)
                writer.writerow(["Producto", "Cantidad", "PrecioUnitario", "Subtotal"])
                for pid, n, q, pu, s in items:
                    writer.writerow([n, q, pu, s])
            jsonPath = os.path.join(folder, f"Ticket_{folio}.json")
            ticketJson = {"Folio": folio, "Fecha": fecha.isoformat(), "Tienda": "CLOTHINGeRP", "Cliente": self.cliente_nombre, "Items": [{"Nombre": n, "Cantidad": q, "PU": pu, "Sub": s} for (_, n, q, pu, s) in items], "Total": total}
            with open(jsonPath, "w", encoding="utf-8") as jf:
                json.dump(ticketJson, jf, indent=2)
            try:
                os.startfile(txtPath)
            except Exception:
                pass
            messagebox.showinfo("Éxito", f"Compra registrada (ID {newVentaId}). Puntos ganados: {earned}")
            self.cart.clear()
            self.update_cart_ui()
        except Exception as ex:
            try:
                conn.rollback()
                conn.close()
            except Exception:
                pass
            print("Error checkout:", ex)
            traceback.print_exc()
            messagebox.showerror("Error", "Ocurrió un error al procesar la compra. Revisa la consola.")

    def on_close(self):
        try:
            self.master.deiconify()
        except Exception:
            pass
        self.destroy()

class AppLogin:
    def __init__(self):
        self.auth = AuthManager(CONN_STRING)
        self.root = tk.Tk()
        self.root.title("Login - CLOTHINGeRP")
        self.root.geometry("420x300")
        self.root.configure(bg=BG)
        frame = tk.Frame(self.root, bg=CARD, padx=16, pady=16)
        frame.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(frame, text="¡Bienvenido!", font=FONT_TITLE, bg=CARD).grid(row=0, column=0, columnspan=2, pady=(0, 8))
        tk.Label(frame, text="Email:", bg=CARD).grid(row=1, column=0, sticky="e")
        self.entEmail = tk.Entry(frame, width=30)
        self.entEmail.grid(row=1, column=1, pady=6)
        tk.Label(frame, text="Contraseña:", bg=CARD).grid(row=2, column=0, sticky="e")
        self.entPwd = tk.Entry(frame, show="*", width=30)
        self.entPwd.grid(row=2, column=1, pady=6)
        tk.Button(frame, text="Ingresar", bg=BANNER, fg="white", command=self.on_login).grid(row=3, column=1, pady=10, sticky="e")
        self.root.bind("<Return>", lambda e: self.on_login())
        self.root.mainloop()

    def on_login(self):
        email = self.entEmail.get().strip()
        pwd = self.entPwd.get()
        if not email or not pwd:
            messagebox.showwarning("Datos incompletos", "Por favor ingresa email y contraseña.")
            return
        ok, cid, nombre = self.auth.authenticate_client(email, pwd)
        if ok:
            self.root.withdraw()
            Tienda(self.root, cid, nombre, CONN_STRING)
        else:
            messagebox.showerror("Error login", "Email o contraseña incorrectos.")

if __name__ == "__main__":
    AppLogin()
