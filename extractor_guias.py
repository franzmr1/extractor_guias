#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EXTRACTOR DE GUÍAS DE REMISIÓN - SUTRIMEX PERU S.A.C. v3.1
Arquitectura modular con extractores específicos por tipo.
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime

# Dependencias
# Preferimos pdfplumber con layout=True porque maneja mejor PDFs con columnas
# como los del portal SUNAT. Si no estuviera disponible, caemos a PyPDF2.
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

# Importar extractores
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extractors_base import COLUMNAS, NOMBRES_COLUMNAS
from extractors_contanet import ContanetExtractor
from extractors_sunat import SunatExtractor


def extraer_texto_pdf(ruta):
    if PDF_LIB == "pdfplumber":
        texto = ""
        with pdfplumber.open(ruta) as pdf:
            for page in pdf.pages:
                # layout=True preserva el orden visual de las columnas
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


def procesar_pdf(ruta, tipo_guia):
    try:
        texto = extraer_texto_pdf(ruta)
        if tipo_guia == "CONTANET":
            extractor = ContanetExtractor(texto, ruta_pdf=ruta)
        else:
            extractor = SunatExtractor(texto)
        datos = extractor.extraer()

        # Generar una fila por cada ítem
        filas = []
        for item in datos.get('items', []):
            fila = {
                'fecha_emision': datos.get('fecha_emision', ''),
                'numero_guia': datos.get('numero_guia', ''),
                'ruc_cliente': datos.get('ruc_cliente', ''),
                'cliente': datos.get('cliente', ''),
                'ruc_proveedor': datos.get('ruc_proveedor', ''),
                'proveedor': datos.get('proveedor', ''),
                'variedad': item.get('variedad', ''),
                'kg': item.get('cantidad', ''),
                'ruc_transportista': datos.get('ruc_transportista', ''),
                'transportista': datos.get('transportista', ''),
                'placa': datos.get('placa', ''),
                'licencia': datos.get('licencia', ''),
                'conductor': datos.get('conductor', ''),
                'zona': datos.get('zona', ''),
                'p_partida': datos.get('p_partida', ''),
                'p_llegada': datos.get('p_llegada', ''),
                'observaciones': datos.get('observaciones', ''),
                'archivo': os.path.basename(ruta)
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
        fila['observaciones'] = f"ERROR: {str(e)}"
        return [fila]


def crear_excel(datos_lista, ruta_salida):
    df = pd.DataFrame(datos_lista, columns=COLUMNAS)
    df.rename(columns=NOMBRES_COLUMNAS, inplace=True)
    # Reemplazar NaN por celdas vacías para que el Excel no muestre "NaN"
    df.fillna('', inplace=True)

    try:
        # Ordenar por número de guía de forma numérica (T001-00001897 < T001-00002353)
        col_guia = 'T°G (N° Guía)'
        df['_orden_serie'] = df[col_guia].astype(str).str.extract(r'^([A-Z]+)')[0]
        df['_orden_num'] = df[col_guia].astype(str).str.extract(r'(\d+)$')[0]
        df['_orden_num'] = pd.to_numeric(df['_orden_num'], errors='coerce').fillna(0)
        df.sort_values(by=['_orden_serie', '_orden_num', 'Fecha de Emisión'],
                       ascending=[True, True, True], inplace=True)
        df.drop(columns=['_orden_serie', '_orden_num'], inplace=True)
    except Exception:
        pass

    with pd.ExcelWriter(ruta_salida, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Guías')
        worksheet = writer.sheets['Guías']

        # Estilo azul en encabezados
        if HAS_OPENPYXL:
            azul_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
            blanco_font = Font(color="FFFFFF", bold=True, size=11)
            thin_border = Border(
                left=Side(style='thin'), right=Side(style='thin'),
                top=Side(style='thin'), bottom=Side(style='thin')
            )
            for cell in worksheet[1]:
                cell.fill = azul_fill
                cell.font = blanco_font
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                cell.border = thin_border

        # Autoajustar columnas
        for column in worksheet.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    cell_len = len(str(cell.value))
                    if cell_len > max_length:
                        max_length = cell_len
                except Exception:
                    pass
            adjusted_width = min(max_length + 2, 60)
            worksheet.column_dimensions[column_letter].width = adjusted_width

        worksheet.freeze_panes = 'A2'

    return ruta_salida


class ExtractorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Extractor de Guías de Remisión - SUTRIMEX v3.1")
        self.root.geometry("900x650")
        self.root.configure(bg="#f0f4f8")

        self.tipo_guia = tk.StringVar(value="CONTANET")
        self.archivos = []

        main_frame = ttk.Frame(root, padding="25")
        main_frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main_frame, text="Extractor de Guías de Remisión",
                  font=("Segoe UI", 18, "bold"), foreground="#1a5276").pack(pady=(0, 5))
        ttk.Label(main_frame, text="SUTRIMEX PERU S.A.C. - v3.1",
                  font=("Segoe UI", 10, "italic"), foreground="#5d6d7e").pack(pady=(0, 15))

        # Selector de tipo
        tipo_frame = ttk.LabelFrame(main_frame, text="Tipo de Guía a Procesar", padding="10")
        tipo_frame.pack(fill=tk.X, pady=5)
        ttk.Radiobutton(tipo_frame, text="GUIAS CONTANET (Plantilla Empresa)",
                        variable=self.tipo_guia, value="CONTANET").pack(anchor=tk.W, pady=2)
        ttk.Radiobutton(tipo_frame, text="GUIAS SUNAT (Portal Estándar)",
                        variable=self.tipo_guia, value="SUNAT").pack(anchor=tk.W, pady=2)

        # Botones
        btn_frame = ttk.Frame(main_frame)
        btn_frame.pack(fill=tk.X, pady=10)
        ttk.Button(btn_frame, text="📁 Seleccionar PDFs",
                   command=self.seleccionar_archivos).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="🗑️ Limpiar lista",
                   command=self.limpiar_lista).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="▶ Procesar y Exportar Excel",
                   command=self.procesar, style="Accent.TButton").pack(side=tk.RIGHT, padx=5)

        # Lista
        list_frame = ttk.Frame(main_frame)
        list_frame.pack(pady=10, fill=tk.BOTH, expand=True)
        self.listbox = tk.Listbox(list_frame, height=10, width=100,
                                  font=("Consolas", 10), selectmode=tk.EXTENDED)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.config(yscrollcommand=scrollbar.set)

        # Progreso
        self.progress = ttk.Progressbar(main_frame, orient=tk.HORIZONTAL,
                                        length=800, mode='determinate')
        self.progress.pack(pady=10)

        # Status
        self.status = ttk.Label(main_frame, text="Listo - 0 archivos seleccionados",
                                  font=("Segoe UI", 9))
        self.status.pack(pady=5)

        # Preview
        ttk.Label(main_frame, text="Vista previa del último procesado:",
                  font=("Segoe UI", 9, "bold")).pack(anchor=tk.W, pady=(10, 0))
        self.preview = tk.Text(main_frame, height=5, width=100, wrap=tk.WORD,
                                 font=("Consolas", 9), bg="#ffffff", state=tk.DISABLED)
        self.preview.pack(pady=5, fill=tk.X)

        style = ttk.Style()
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))

    def seleccionar_archivos(self):
        archivos = filedialog.askopenfilenames(
            title=f"Seleccionar Guías {self.tipo_guia.get()} (PDF)",
            filetypes=[("Archivos PDF", "*.pdf"), ("Todos los archivos", "*.*")]
        )
        if archivos:
            self.archivos = list(archivos)
            self.listbox.delete(0, tk.END)
            for arch in self.archivos:
                self.listbox.insert(tk.END, os.path.basename(arch))
            self.status.config(text=f"{len(self.archivos)} archivos {self.tipo_guia.get()} seleccionados")

    def limpiar_lista(self):
        self.archivos = []
        self.listbox.delete(0, tk.END)
        self.status.config(text="0 archivos seleccionados")
        self.preview.config(state=tk.NORMAL)
        self.preview.delete(1.0, tk.END)
        self.preview.config(state=tk.DISABLED)

    def procesar(self):
        if not self.archivos:
            messagebox.showwarning("Advertencia", "No se han seleccionado archivos PDF")
            return
        if pd is None:
            messagebox.showerror("Error", "Pandas no está instalado.\nEjecute: pip install pandas openpyxl")
            return

        tipo = self.tipo_guia.get()
        ruta_salida = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            title=f"Guardar Excel - Guías {tipo}",
            initialfile=f"Guias_{tipo}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
        )
        if not ruta_salida:
            return

        self.progress['maximum'] = len(self.archivos)
        self.progress['value'] = 0

        datos_totales = []
        errores = []

        for i, archivo in enumerate(self.archivos):
            self.status.config(text=f"Procesando {i+1}/{len(self.archivos)}: {os.path.basename(archivo)}")
            self.root.update_idletasks()

            filas = procesar_pdf(archivo, tipo)
            if filas and filas[0].get('observaciones', '').startswith('ERROR'):
                errores.append(f"{os.path.basename(archivo)}: {filas[0]['observaciones']}")
            datos_totales.extend(filas)

            if i == len(self.archivos) - 1 and filas:
                f = filas[0]
                preview_text = f"Guía: {f.get('numero_guia', 'N/A')} | Variedad: {f.get('variedad', 'N/A')}\n"
                preview_text += f"Cliente: {f.get('cliente', 'N/A')} | Proveedor: {f.get('proveedor', 'N/A')}\n"
                preview_text += f"Conductor: {f.get('conductor', 'N/A')} | Placa: {f.get('placa', 'N/A')}\n"
                preview_text += f"KG: {f.get('kg', 'N/A')} | Zona: {f.get('zona', 'N/A')}"
                self.preview.config(state=tk.NORMAL)
                self.preview.delete(1.0, tk.END)
                self.preview.insert(tk.END, preview_text)
                self.preview.config(state=tk.DISABLED)

            self.progress['value'] = i + 1

        try:
            crear_excel(datos_totales, ruta_salida)
            mensaje = f"✅ Exportación exitosa!\n\nArchivo: {ruta_salida}\n\n"
            mensaje += f"Total filas generadas: {len(datos_totales)}\n"
            mensaje += f"Tipo procesado: {tipo}"
            if errores:
                mensaje += f"\n\n⚠️ Errores ({len(errores)}):\n" + "\n".join(errores[:5])
                if len(errores) > 5:
                    mensaje += f"\n... y {len(errores) - 5} más"
            messagebox.showinfo("Éxito", mensaje)
            self.status.config(text=f"Completado. {len(datos_totales)} filas exportadas.")
        except Exception as e:
            messagebox.showerror("Error", f"Error al crear Excel: {str(e)}")
            self.status.config(text="Error en exportación")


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
    app = ExtractorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()