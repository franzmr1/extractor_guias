"""Utilidades y constantes compartidas para los extractores de guías."""

import re

# -----------------------------------------------------------------------
# VARIEDADES
# HASS ORGANICA debe ir ANTES que HASS para detectar correctamente
# "PALTA HASS DESCARTE ORGANICA" (HASS y ORGANICA no son contiguos).
# -----------------------------------------------------------------------
_ALIAS: list[tuple[str, str]] = [
    # HASS ORGÁNICA — HASS y ORGANICA en la misma línea (cualquier orden)
    (r'HASS[^\n]*ORGAN[IÍ]C[AO]|ORGAN[IÍ]C[AO][^\n]*HASS', 'HASS ORGANICA'),
    (r'HASS[^\n]*\bORG\b|\bORG\b[^\n]*HASS',                'HASS ORGANICA'),
    # HASS convencional
    (r'\bHASS\b',                                             'HASS'),
    # Resto de variedades
    (r'\bFUERTE\b',                                           'FUERTE'),
    (r'\bMALUMA\b',                                           'MALUMA'),
    (r'\bZUTANO\b',                                           'ZUTANO'),
    (r'\bGEM\b',                                              'GEM'),
    (r'\bETTINGER\b',                                         'ETTINGER'),
    (r'\bNAVAL\b',                                            'NAVAL'),
    (r'\bDESMEDRO\b',                                         'DESMEDRO'),
    (r'\bBINES?\b',                                           'BINES'),
    (r'\bJABAS?\b',                                           'JABAS'),
]

_ALIAS_COMPILED = [(re.compile(pat, re.IGNORECASE), canon) for pat, canon in _ALIAS]

# -----------------------------------------------------------------------
# COLUMNAS — orden en el Excel
# 'motivo' se ubica entre 'numero_guia' y 'ruc_cliente'
# -----------------------------------------------------------------------
COLUMNAS = [
    'fecha_emision',
    'numero_guia',
    'motivo',          # ← NUEVA columna entre N° Guía y RUC Cliente
    'ruc_cliente',
    'cliente',
    'ruc_proveedor',
    'proveedor',
    'variedad',
    'kg',
    'ruc_transportista',
    'transportista',
    'placa',
    'licencia',
    'conductor',
    'zona',
    'p_partida',
    'p_llegada',
    'observaciones',
    'archivo',
]

NOMBRES_COLUMNAS = {
    'fecha_emision':     'Fecha de Emisión',
    'numero_guia':       'T°G (N° Guía)',
    'motivo':            'Motivo de Traslado',   # ← nombre en Excel
    'ruc_cliente':       'RUC Cliente',
    'cliente':           'Cliente',
    'ruc_proveedor':     'RUC/DNI Proveedor',
    'proveedor':         'Proveedor',
    'variedad':          'Variedad',
    'kg':                'KG',
    'ruc_transportista': 'RUC Transportista',
    'transportista':     'Transportista',
    'placa':             'Placa',
    'licencia':          'N° Licencia',
    'conductor':         'Nom. Conductor',
    'zona':              'Zona',
    'p_partida':         'P. Partida',
    'p_llegada':         'P. Llegada',
    'observaciones':     'Observaciones',
    'archivo':           'Archivo Origen',
}


# -----------------------------------------------------------------------
# Normalización
# -----------------------------------------------------------------------

def normalizar_texto(texto: str) -> str:
    if not texto:
        return ""
    texto = texto.replace('\r\n', '\n').replace('\r', '\n')
    texto = texto.replace('\ufffd', ' ')
    lineas = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in texto.split('\n')]
    return '\n'.join(ln for ln in lineas if ln)


def limpiar_valor(valor: str, prefijos=None) -> str:
    if not valor:
        return ""
    valor = valor.strip()
    if prefijos:
        for pref in prefijos:
            valor = re.sub(pref, '', valor, flags=re.IGNORECASE).strip()
    valor = re.sub(r'^[\s:：]+', '', valor).strip()
    return valor


# -----------------------------------------------------------------------
# Extracción de variedad
# -----------------------------------------------------------------------

def extraer_variedad(texto: str) -> str:
    """
    Detecta la variedad canónica.
    'HASS ORGANICA' se detecta aunque en el PDF aparezca como
    'PALTA HASS DESCARTE ORGANICA' (HASS y ORGANICA separados por DESCARTE).
    """
    if not texto:
        return "OTRO"
    for rx, canon in _ALIAS_COMPILED:
        if rx.search(texto):
            return canon
    return "OTRO"


# -----------------------------------------------------------------------
# RUC / DNI
# -----------------------------------------------------------------------

_RUC_RE    = re.compile(r'\b(\d{11})\b')
_DNI_RE    = re.compile(r'\b(\d{8})\b')
_SPLIT_RUC = re.compile(r'N[°ºo\s]*(\d{3})\s*\n(\d{8,})', re.IGNORECASE)


def extraer_rucs(texto: str) -> list[tuple[str, int]]:
    rucs: list[tuple[str, int]] = []
    for m in _RUC_RE.finditer(texto):
        rucs.append((m.group(1), m.start()))
    for m in _SPLIT_RUC.finditer(texto):
        concat = m.group(1) + m.group(2)
        if len(concat) == 11:
            rucs.append((concat, m.start()))
    return rucs


def extraer_ruc_linea(linea: str) -> str:
    if not linea:
        return ""
    m = _RUC_RE.search(linea)
    return m.group(1) if m else ""


def extraer_dni_linea(linea: str) -> str:
    if not linea:
        return ""
    if _RUC_RE.search(linea):
        return ""
    m = _DNI_RE.search(linea)
    return m.group(1) if m else ""