#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR DE GUÍAS DE REMISIÓN - SUTRIMEX PERU S.A.C. v3.2
Arquitectura modular con extractores específicos por tipo.
Mejoras v3.2:
  - Procesamiento en hilo separado (no congela la interfaz)
  - Barra de progreso con porcentaje y archivo actual
  - Variedad mejorada: HASS ORGANICA vs HASS, FUERTE, MALUMA, ZUTANO, GEM, ETTINGER
  - Detección de zona robusta (zona 03:, zona:03, zona fresco, z-03, zn03…)
  - Optimizado para grandes lotes sin colgarse
"""

import os
import sys
import threading
import queue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime

# -----------------------------------------------------------------------
# Dependencias PDF
# -----------------------------------------------------------------------
PDF_LIB = None
try:
    import pdfplumber
    PDF_LIB = "pdfplumber"
except ImportError:
    try:
        from PyPDF2 import PdfReader
        PDF_LIB = "pypdf2"
    except ImportError:
        pass

try:
    import pandas as pd
except ImportError:
    pd = None

try:
    from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

# Importar extractores (deben estar en el mismo directorio)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extractors_base import COLUMNAS, NOMBRES_COLUMNAS
from extractors_contanet import ContanetExtractor
from extractors_sunat import SunatExtractor


# -----------------------------------------------------------------------
# Lectura de PDF
# -----------------------------------------------------------------------

def extraer_texto_pdf(ruta: str) -> str:
    if PDF_LIB == "pdfplumber":
        texto = ""
        with pdfplumber.open(ruta) as pdf:
            for page in pdf.pages:
                txt = page.extract_text(layout=True)
                if txt:
                    texto += txt + "\n"
        return texto
    elif PDF_LIB == "pypdf2":
        reader = PdfReader(ruta)
        texto = ""
        for page in reader.pages:
            txt = page.extract_text()
            if txt:
                texto += txt + "\n"
        return texto
    else:
        raise ImportError("Instale pdfplumber: pip install pdfplumber")


# -----------------------------------------------------------------------
# Procesamiento de un PDF → lista de filas
# -----------------------------------------------------------------------

def procesar_pdf(ruta: str, tipo_guia: str) -> list[dict]:
    try:
        texto = extraer_texto_pdf(ruta)
        if tipo_guia == "CONTANET":
            extractor = ContanetExtractor(texto, ruta_pdf=ruta)
        else:
            extractor = SunatExtractor(texto)

        datos = extractor.extraer()

        filas: list[dict] = []
        for item in datos.get('items', []):
            fila = {
                'fecha_emision':     datos.get('fecha_emision', ''),
                'numero_guia':       datos.get('numero_guia', ''),
                'motivo':            datos.get('motivo', ''),   # ← nueva columna
                'ruc_cliente':       datos.get('ruc_cliente', ''),
                'cliente':           datos.get('cliente', ''),
                'ruc_proveedor':     datos.get('ruc_proveedor', ''),
                'proveedor':         datos.get('proveedor', ''),
                'variedad':          item.get('variedad', ''),
                'kg':                item.get('cantidad', ''),
                'ruc_transportista': datos.get('ruc_transportista', ''),
                'transportista':     datos.get('transportista', ''),
                'placa':             datos.get('placa', ''),
                'licencia':          datos.get('licencia', ''),
                'conductor':         datos.get('conductor', ''),
                'zona':              datos.get('zona', ''),
                'p_partida':         datos.get('p_partida', ''),
                'p_llegada':         datos.get('p_llegada', ''),
                'observaciones':     datos.get('observaciones', ''),
                'archivo':           os.path.basename(ruta),
            }
            filas.append(fila)

        if not filas:
            fila = {k: '' for k in COLUMNAS}
            fila['archivo'] = os.path.basename(ruta)
            filas.append(fila)

        return filas

    except Exception as e:
        fila = {k: '' for k in COLUMNAS}
        fila['archivo'] = os.path.basename(ruta)
        fila['observaciones'] = f"ERROR: {e}"
        return [fila]


# -----------------------------------------------------------------------
# Exportación a Excel
# -----------------------------------------------------------------------

def crear_excel(datos_lista: list[dict], ruta_salida: str) -> str:
    df = pd.DataFrame(datos_lista, columns=COLUMNAS)
    df.rename(columns=NOMBRES_COLUMNAS, inplace=True)
    df.fillna('', inplace=True)

    # Ordenar por número de guía
    try:
        col_guia = 'T°G (N° Guía)'
        df['_serie'] = df[col_guia].astype(str).str.extract(r'^([A-Z]+)')[0]
        df['_num']   = pd.to_numeric(
            df[col_guia].astype(str).str.extract(r'(\d+)$')[0],
            errors='coerce'
        ).fillna(0)
        df.sort_values(by=['_serie', '_num', 'Fecha de Emisión'],
                       ascending=[True, True, True], inplace=True)
        df.drop(columns=['_serie', '_num'], inplace=True)
    except Exception:
        pass

    with pd.ExcelWriter(ruta_salida, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Guías')
        ws = writer.sheets['Guías']

        if HAS_OPENPYXL:
            azul_fill  = PatternFill(start_color="1F4E78", end_color="1F4E78",
                                     fill_type="solid")
            blanco_font = Font(color="FFFFFF", bold=True, size=11)
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )
            for cell in ws[1]:
                cell.fill      = azul_fill
                cell.font      = blanco_font
                cell.alignment = Alignment(horizontal='center', vertical='center',
                                           wrap_text=True)
                cell.border    = thin_border

            for col in ws.columns:
                max_len = 0
                col_letter = get_column_letter(col[0].column)
                for cell in col:
                    try:
                        if len(str(cell.value)) > max_len:
                            max_len = len(str(cell.value))
                    except Exception:
                        pass
                ws.column_dimensions[col_letter].width = min(max_len + 2, 60)

        ws.freeze_panes = 'A2'

    return ruta_salida


# -----------------------------------------------------------------------
# GUI
# -----------------------------------------------------------------------

class ExtractorApp:

    def __init__(self, root: tk.Tk):
        self.root     = root
        self.root.title("Extractor de Guías de Remisión - SUTRIMEX v3.2")
        self.root.geometry("950x700")
        self.root.configure(bg="#f0f4f8")
        self.root.resizable(True, True)

        self.tipo_guia = tk.StringVar(value="CONTANET")
        self.archivos: list[str] = []

        # Cola de mensajes entre el hilo de procesamiento y la GUI
        self._queue: queue.Queue = queue.Queue()

        self._build_ui()
        # Arrancar el polling de la cola
        self.root.after(100, self._poll_queue)

    # ------------------------------------------------------------------
    # Construcción de la interfaz
    # ------------------------------------------------------------------

    def _build_ui(self):
        main = ttk.Frame(self.root, padding="25")
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main, text="Extractor de Guías de Remisión",
                  font=("Segoe UI", 18, "bold"), foreground="#1a5276").pack(pady=(0, 4))
        ttk.Label(main, text="SUTRIMEX PERU S.A.C. - v3.2",
                  font=("Segoe UI", 10, "italic"), foreground="#5d6d7e").pack(pady=(0, 12))

        # Tipo de guía
        tipo_frame = ttk.LabelFrame(main, text="Tipo de Guía a Procesar", padding="10")
        tipo_frame.pack(fill=tk.X, pady=5)
        ttk.Radiobutton(tipo_frame, text="GUÍAS CONTANET (Plantilla Empresa)",
                        variable=self.tipo_guia, value="CONTANET").pack(anchor=tk.W, pady=2)
        ttk.Radiobutton(tipo_frame, text="GUÍAS SUNAT (Portal Estándar)",
                        variable=self.tipo_guia, value="SUNAT").pack(anchor=tk.W, pady=2)

        # Botones
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X, pady=10)
        self.btn_select  = ttk.Button(btn_frame, text="📁 Seleccionar PDFs",
                                      command=self.seleccionar_archivos)
        self.btn_select.pack(side=tk.LEFT, padx=5)
        self.btn_clear   = ttk.Button(btn_frame, text="🗑️ Limpiar lista",
                                      command=self.limpiar_lista)
        self.btn_clear.pack(side=tk.LEFT, padx=5)
        self.btn_process = ttk.Button(btn_frame, text="▶ Procesar y Exportar Excel",
                                      command=self.procesar)
        self.btn_process.pack(side=tk.RIGHT, padx=5)

        # Lista de archivos
        list_frame = ttk.Frame(main)
        list_frame.pack(pady=8, fill=tk.BOTH, expand=True)
        self.listbox = tk.Listbox(list_frame, height=10, width=100,
                                  font=("Consolas", 10), selectmode=tk.EXTENDED)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.listbox.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.config(yscrollcommand=sb.set)

        # Barra de progreso + etiqueta de porcentaje
        prog_frame = ttk.Frame(main)
        prog_frame.pack(fill=tk.X, pady=6)
        self.progress = ttk.Progressbar(prog_frame, orient=tk.HORIZONTAL,
                                        mode='determinate', length=700)
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.lbl_pct = ttk.Label(prog_frame, text="0%", width=6,
                                 font=("Segoe UI", 9, "bold"))
        self.lbl_pct.pack(side=tk.LEFT)

        # Estado
        self.lbl_status = ttk.Label(main, text="Listo — 0 archivos seleccionados",
                                    font=("Segoe UI", 9))
        self.lbl_status.pack(pady=4)

        # Vista previa
        ttk.Label(main, text="Vista previa del último archivo procesado:",
                  font=("Segoe UI", 9, "bold")).pack(anchor=tk.W, pady=(10, 0))
        self.preview = tk.Text(main, height=5, width=110, wrap=tk.WORD,
                               font=("Consolas", 9), bg="#ffffff", state=tk.DISABLED)
        self.preview.pack(pady=5, fill=tk.X)

    # ------------------------------------------------------------------
    # Acciones de la barra de botones
    # ------------------------------------------------------------------

    def seleccionar_archivos(self):
        archivos = filedialog.askopenfilenames(
            title=f"Seleccionar Guías {self.tipo_guia.get()} (PDF)",
            filetypes=[("Archivos PDF", "*.pdf"), ("Todos los archivos", "*.*")]
        )
        if archivos:
            self.archivos = list(archivos)
            self.listbox.delete(0, tk.END)
            for a in self.archivos:
                self.listbox.insert(tk.END, os.path.basename(a))
            n = len(self.archivos)
            self.lbl_status.config(
                text=f"{n} archivo{'s' if n > 1 else ''} {self.tipo_guia.get()} seleccionado{'s' if n > 1 else ''}"
            )

    def limpiar_lista(self):
        self.archivos = []
        self.listbox.delete(0, tk.END)
        self.lbl_status.config(text="Listo — 0 archivos seleccionados")
        self.progress['value'] = 0
        self.lbl_pct.config(text="0%")
        self._set_preview("")

    # ------------------------------------------------------------------
    # Procesamiento (en hilo separado para no bloquear la UI)
    # ------------------------------------------------------------------

    def procesar(self):
        if not self.archivos:
            messagebox.showwarning("Advertencia", "No se han seleccionado archivos PDF.")
            return
        if pd is None:
            messagebox.showerror(
                "Error",
                "Pandas no está instalado.\nEjecute: pip install pandas openpyxl"
            )
            return

        tipo = self.tipo_guia.get()
        ruta_salida = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            title=f"Guardar Excel — Guías {tipo}",
            initialfile=f"Guias_{tipo}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        )
        if not ruta_salida:
            return

        # Deshabilitar botones durante el procesamiento
        self._set_buttons_state(tk.DISABLED)
        self.progress['maximum'] = len(self.archivos)
        self.progress['value']   = 0
        self.lbl_pct.config(text="0%")
        self.lbl_status.config(text="Iniciando procesamiento…")

        # Lanzar hilo
        hilo = threading.Thread(
            target=self._worker,
            args=(self.archivos[:], tipo, ruta_salida),
            daemon=True
        )
        hilo.start()

    def _worker(self, archivos: list[str], tipo: str, ruta_salida: str):
        """Corre en un hilo secundario; comunica avance mediante self._queue."""
        datos_totales: list[dict] = []
        errores: list[str]        = []
        total = len(archivos)

        for i, archivo in enumerate(archivos):
            nombre = os.path.basename(archivo)
            # Notificar inicio de este archivo
            self._queue.put(('progress', i, total, nombre, None))

            filas = procesar_pdf(archivo, tipo)

            if filas and filas[0].get('observaciones', '').startswith('ERROR'):
                errores.append(f"{nombre}: {filas[0]['observaciones']}")

            datos_totales.extend(filas)

            # Enviar preview del último archivo
            if i == total - 1 and filas:
                f = filas[0]
                preview = (
                    f"Guía: {f.get('numero_guia','N/A')}  |  "
                    f"Variedad: {f.get('variedad','N/A')}\n"
                    f"Cliente: {f.get('cliente','N/A')}  |  "
                    f"Proveedor: {f.get('proveedor','N/A')}\n"
                    f"Conductor: {f.get('conductor','N/A')}  |  "
                    f"Placa: {f.get('placa','N/A')}\n"
                    f"KG: {f.get('kg','N/A')}  |  "
                    f"Zona: {f.get('zona','N/A')}"
                )
                self._queue.put(('preview', preview))

        # Crear Excel
        try:
            crear_excel(datos_totales, ruta_salida)
            self._queue.put(('done', datos_totales, errores, ruta_salida, tipo, None))
        except Exception as e:
            self._queue.put(('done', datos_totales, errores, ruta_salida, tipo, str(e)))

    # ------------------------------------------------------------------
    # Polling de la cola (actualiza la GUI desde el hilo principal)
    # ------------------------------------------------------------------

    def _poll_queue(self):
        try:
            while True:
                msg = self._queue.get_nowait()
                tipo_msg = msg[0]

                if tipo_msg == 'progress':
                    _, idx, total, nombre, _ = msg
                    completados = idx + 1
                    pct = int(completados / total * 100)
                    self.progress['value'] = completados
                    self.lbl_pct.config(text=f"{pct}%")
                    self.lbl_status.config(
                        text=f"Procesando {completados}/{total} ({pct}%): {nombre}"
                    )

                elif tipo_msg == 'preview':
                    self._set_preview(msg[1])

                elif tipo_msg == 'done':
                    _, datos, errores, ruta, tipo_g, error_excel = msg
                    self._set_buttons_state(tk.NORMAL)
                    self.progress['value'] = self.progress['maximum']
                    self.lbl_pct.config(text="100%")

                    if error_excel:
                        messagebox.showerror("Error al crear Excel",
                                             f"Error al crear Excel: {error_excel}")
                        self.lbl_status.config(text="Error en exportación.")
                    else:
                        total_filas = len(datos)
                        self.lbl_status.config(
                            text=f"✅ Completado — {total_filas} filas exportadas."
                        )
                        msg_box = (
                            f"✅ Exportación exitosa!\n\n"
                            f"Archivo: {ruta}\n\n"
                            f"Total filas generadas: {total_filas}\n"
                            f"Tipo procesado: {tipo_g}"
                        )
                        if errores:
                            msg_box += f"\n\n⚠️ Errores ({len(errores)}):\n"
                            msg_box += "\n".join(errores[:5])
                            if len(errores) > 5:
                                msg_box += f"\n… y {len(errores) - 5} más"
                        messagebox.showinfo("Éxito", msg_box)

        except queue.Empty:
            pass

        # Reprogramar polling cada 100 ms
        self.root.after(100, self._poll_queue)

    # ------------------------------------------------------------------
    # Utilidades de UI
    # ------------------------------------------------------------------

    def _set_buttons_state(self, state):
        self.btn_select.config(state=state)
        self.btn_clear.config(state=state)
        self.btn_process.config(state=state)

    def _set_preview(self, texto: str):
        self.preview.config(state=tk.NORMAL)
        self.preview.delete(1.0, tk.END)
        if texto:
            self.preview.insert(tk.END, texto)
        self.preview.config(state=tk.DISABLED)


# -----------------------------------------------------------------------
# Entry point
# -----------------------------------------------------------------------

def main():
    if PDF_LIB is None:
        print("ERROR: No se encontró librería para leer PDFs.")
        print("Instale con: pip install pdfplumber")
        sys.exit(1)
    if pd is None:
        print("ERROR: Pandas no está instalado.")
        print("Instale con: pip install pandas openpyxl")
        sys.exit(1)

    root = tk.Tk()
    ExtractorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()