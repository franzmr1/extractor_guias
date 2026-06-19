"""Utilidades y constantes compartidas para los extractores de guías."""
import re

VARIEDADES = [
    "HASS ORGANICA", "HASS", "FUERTE", "MALUMA", "ZUTANO",
    "BINES", "JABAS", "DESMEDRO", "ETTINGER", "NAVAL", "GEM"
]

COLUMNAS = [
    'fecha_emision', 'numero_guia', 'ruc_cliente', 'cliente',
    'ruc_proveedor', 'proveedor', 'variedad', 'kg',
    'ruc_transportista', 'transportista', 'placa', 'licencia',
    'conductor', 'zona', 'p_partida', 'p_llegada', 'observaciones',
    'archivo'
]

NOMBRES_COLUMNAS = {
    'fecha_emision': 'Fecha de Emisión',
    'numero_guia': 'T°G (N° Guía)',
    'ruc_cliente': 'RUC Cliente',
    'cliente': 'Cliente',
    'ruc_proveedor': 'RUC/DNI Proveedor',
    'proveedor': 'Proveedor',
    'variedad': 'Variedad',
    'kg': 'KG',
    'ruc_transportista': 'RUC Transportista',
    'transportista': 'Transportista',
    'placa': 'Placa',
    'licencia': 'N° Licencia',
    'conductor': 'Nom. Conductor',
    'zona': 'Zona',
    'p_partida': 'P. Partida',
    'p_llegada': 'P. Llegada',
    'observaciones': 'Observaciones',
    'archivo': 'Archivo Origen'
}


def normalizar_texto(texto):
    """Normaliza saltos de línea y caracteres de relleno comunes en PDFs."""
    if not texto:
        return ""
    texto = texto.replace('\r\n', '\n').replace('\r', '\n')
    # Algunos PDFs vienen con el caracter "�" en lugar de tildes/°.
    # Lo reemplazamos por un espacio para no romper palabras.
    texto = texto.replace('�', ' ')
    # Unifica espacios múltiples pero conserva saltos de línea.
    lineas = [re.sub(r'\s+', ' ', ln).strip() for ln in texto.split('\n')]
    return '\n'.join(ln for ln in lineas if ln)


def limpiar_valor(valor, prefijos=None):
    """Limpia dos puntos, espacios y prefijos comunes de un valor extraído."""
    if not valor:
        return ""
    valor = valor.strip()
    if prefijos:
        for pref in prefijos:
            valor = re.sub(pref, '', valor, flags=re.IGNORECASE).strip()
    # Quita leading colons y espacios
    valor = re.sub(r'^[\s:：]+', '', valor).strip()
    return valor


def extraer_variedad(texto):
    """Devuelve la primera variedad encontrada en el texto (ordenadas de más larga a corta)."""
    if not texto:
        return "OTRO"
    desc_u = texto.upper()
    for var in sorted(VARIEDADES, key=len, reverse=True):
        if var in desc_u:
            return var
    return "OTRO"


def extraer_rucs(texto):
    """Extrae RUCs válidos (11 dígitos) con su posición en el texto."""
    rucs = []
    for m in re.finditer(r'\b(\d{11})\b', texto):
        rucs.append((m.group(1), m.start()))
    # RUCs partidos: N°XXX\nXXXXXXXXX
    for m in re.finditer(r'N[°ºo\s]*(\d{3})\s*\n(\d{8,})', texto, re.IGNORECASE):
        concat = m.group(1) + m.group(2)
        if len(concat) == 11:
            rucs.append((concat, m.start()))
    return rucs


def extraer_ruc_linea(linea):
    """Extrae el primer RUC de 11 dígitos de una línea."""
    if not linea:
        return ""
    m = re.search(r'\b(\d{11})\b', linea)
    return m.group(1) if m else ""


def extraer_dni_linea(linea):
    """Extrae el primer DNI de 8 dígitos de una línea, si no forma parte de un RUC."""
    if not linea:
        return ""
    if re.search(r'\d{11}', linea):
        return ""
    m = re.search(r'\b(\d{8})\b', linea)
    return m.group(1) if m else ""
