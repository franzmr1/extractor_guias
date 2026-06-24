"""Extractor específico para Guías de Remisión formato CONTANET."""

import re
from extractors_base import (
    extraer_variedad, extraer_ruc_linea, extraer_dni_linea,
    normalizar_texto, limpiar_valor
)

# -----------------------------------------------------------------------
# Footer / texto legal a ignorar
# -----------------------------------------------------------------------
FOOTER_RE = re.compile(
    r'Esta\s+es\s+una\s+representaci[oó]n\s+impresa|'
    r'Puede\s+verificarla\s+utilizando\s+su\s+clave\s+SOL',
    re.IGNORECASE
)


# -----------------------------------------------------------------------
# Extracción de zona  (nueva versión robusta)
# -----------------------------------------------------------------------

def _extraer_zona_de_observaciones(texto_obs: str) -> str:
    """
    Extrae la zona de las Observaciones.

    Formatos detectados en guías reales:
      • "Zona: FRESCO-pronatur"   → ZONA FRESCO-pronatur
      • "Zona: Fresco"            → ZONA Fresco
      • "Zona: 01 - Fresco"       → ZONA 01 - Fresco
      • "ZONA FRESCO"             → ZONA FRESCO
      • "ZONA FRESCO CAMBIO DE GUIA"  → ZONA FRESCO
      • "ZONA 4 YAUTANPESO …"    → ZONA 4 YAUTANPESO …
      • "ZONA 03: MOTUPE"         → ZONA 03: MOTUPE

    NO se captura si el footer aparece en el texto.
    """
    # Truncar footer antes de buscar
    fm = FOOTER_RE.search(texto_obs)
    if fm:
        texto_obs = texto_obs[:fm.start()].strip()
    if not texto_obs:
        return ''

    # 1. Patrón "Zona: VALOR" o "Zona - VALOR" (mayúsculas/minúsculas)
    #    Captura todo hasta fin de línea, excluyendo el footer
    m = re.search(r'\bZona\s*[:\-]\s*(.{1,60}?)(?:\n|$)', texto_obs, re.IGNORECASE)
    if m:
        val = m.group(1).strip().rstrip('.,')
        # Verificar que el valor no contenga texto de footer
        if val and not FOOTER_RE.search(val):
            return f'ZONA {val}'

    # 2. "ZONA FRESCO [descripcion opcional]"
    m = re.search(r'\bZONA\s+FRESCO\b(.{0,60}?)(?:\n|$)', texto_obs, re.IGNORECASE)
    if m:
        extra = m.group(1).strip().rstrip('.,')
        if extra and not FOOTER_RE.search(extra):
            # Solo incluir si parece descripción real (no footer ni frase larga)
            # Limitar a ≤ 4 palabras para evitar capturar texto de observaciones
            palabras = extra.split()
            if len(palabras) <= 4:
                return f'ZONA FRESCO {extra}'.strip()
        return 'ZONA FRESCO'

    # 3. "ZONA N descripcion"
    m = re.search(r'\bZONA\s+(\d{1,2})\s*[:\-]?\s*(.{0,60}?)(?:\n|$)', texto_obs, re.IGNORECASE)
    if m:
        num  = m.group(1)
        desc = m.group(2).strip().rstrip('.,')
        if desc and not FOOTER_RE.search(desc):
            return f'ZONA {num} {desc}'.strip()
        return f'ZONA {num}'

    return ''


# -----------------------------------------------------------------------
# Helper pdfplumber para puntos de partida/llegada
# -----------------------------------------------------------------------

def _extraer_puntos_con_pdfplumber(ruta_pdf: str):
    try:
        import pdfplumber
    except ImportError:
        return None, None
    try:
        with pdfplumber.open(ruta_pdf) as pdf:
            page = pdf.pages[0]
            words = page.extract_words()

        def buscar(palabra):
            for w in words:
                if palabra.lower() in w['text'].lower():
                    return w
            return None

        w_p = buscar('PuntoPartida') or buscar('Punto de Partida')
        w_l = buscar('PuntoLLegada') or buscar('Punto de Llegada')
        if not w_p or not w_l:
            return None, None

        y_p    = float(w_p['top'])
        y_l    = float(w_l['top'])
        y_med  = (y_p + y_l) / 2
        x_min  = max(float(w_p['x0']), float(w_l['x0'])) + 60

        partida, llegada = [], []
        for w in words:
            x, y, txt = float(w['x0']), float(w['top']), w['text']
            if x < x_min:
                continue
            if 'partida' in txt.lower() or 'llegada' in txt.lower() or txt == ':':
                continue
            if y_p - 15 < y < y_med:
                partida.append((y, txt))
            elif y_med <= y < y_l + 15:
                llegada.append((y, txt))

        p = ' '.join(t for _, t in sorted(partida, key=lambda x: x[0]))
        l = ' '.join(t for _, t in sorted(llegada, key=lambda x: x[0]))
        return p, l
    except Exception:
        return None, None


# -----------------------------------------------------------------------
# Extractor principal
# -----------------------------------------------------------------------

class ContanetExtractor:
    """Extractor robusto para guías generadas desde ERP CONTANET."""

    def __init__(self, texto: str, ruta_pdf: str | None = None):
        self.texto    = normalizar_texto(texto)
        self.lines    = self.texto.split('\n')
        self.ruta_pdf = ruta_pdf

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------

    def _idx(self, patron: str, inicio: int = 0) -> int:
        rx = re.compile(patron, re.IGNORECASE)
        for i in range(inicio, len(self.lines)):
            if rx.search(self.lines[i]):
                return i
        return -1

    def _slice_lines(self, pat_ini: str, pat_fin: str | None = None,
                     default_fin: int | None = None) -> list[str]:
        ini = self._idx(pat_ini)
        if ini < 0:
            return []
        fin = self._idx(pat_fin, ini + 1) if pat_fin else -1
        if fin < 0:
            fin = default_fin if default_fin is not None else len(self.lines)
        return self.lines[ini + 1:fin]

    def _extraer_seccion_texto(self, ini_pat: str, fin_pat: str | None = None) -> str:
        m = re.search(ini_pat, self.texto, re.IGNORECASE)
        if not m:
            return ""
        sub = self.texto[m.end():]
        if fin_pat:
            fm = re.search(fin_pat, sub, re.IGNORECASE)
            if fm:
                sub = sub[:fm.start()]
        fm = FOOTER_RE.search(sub)
        if fm:
            sub = sub[:fm.start()]
        return sub.strip()

    # ------------------------------------------------------------------
    # Campos individuales
    # ------------------------------------------------------------------

    def _extraer_fecha(self) -> str:
        for pat in [
            r'Fecha\s*y\s*Hora\s*de\s*emision\s*[:\s]+(\d{2}/\d{2}/\d{4})',
            r'Fecha\s*y\s*hora\s*de\s*emisi[óo]n\s*[:\s]+(\d{2}/\d{2}/\d{4})',
            r'(\d{2}/\d{2}/\d{4})\s*\d{2}:\d{2}:\d{2}',
        ]:
            m = re.search(pat, self.texto, re.IGNORECASE)
            if m:
                return m.group(1)
        return ""

    def _extraer_numero_guia(self) -> str:
        for pat in [
            r'N[°ºo]?\s*([A-Z]\d{3}\s*-\s*\d+)',
            r'N[°ºo]?\s*([A-Z0-9]+\s*-\s*\d+)',
        ]:
            m = re.search(pat, self.texto, re.IGNORECASE)
            if m:
                return re.sub(r'\s+', '', m.group(1))
        return ""

    def _extraer_destinatario(self) -> tuple[str, str]:
        for i, line in enumerate(self.lines):
            if re.search(r'Datos\s*del\s*Destinatario', line, re.IGNORECASE):
                resto = re.sub(r'Datos\s*del\s*Destinatario\s*[:\s]*', '', line,
                               flags=re.IGNORECASE).strip()
                ruc = extraer_ruc_linea(resto)
                if not ruc and i + 1 < len(self.lines):
                    ruc = extraer_ruc_linea(self.lines[i + 1])
                nombre = re.sub(r'\b\d{11}\b', '', resto).strip()
                nombre = re.sub(r'R\.?U\.?C\.?\s*[:\s]*', '', nombre,
                                flags=re.IGNORECASE).strip()
                nombre = re.sub(r'-\s*REGISTRO.*$', '', nombre,
                                flags=re.IGNORECASE).strip()
                if len(nombre) > 3:
                    return nombre, ruc
                for j in range(i + 1, min(i + 4, len(self.lines))):
                    cand = self.lines[j].strip()
                    if cand and not re.search(r'Datos\s*del', cand, re.IGNORECASE):
                        cand_ruc    = extraer_ruc_linea(cand)
                        cand_nombre = re.sub(r'\b\d{11}\b', '', cand).strip()
                        cand_nombre = re.sub(r'R\.?U\.?C\.?\s*[:\s]*', '',
                                             cand_nombre, flags=re.IGNORECASE).strip()
                        if cand_ruc:
                            return cand_nombre, cand_ruc
        return "", ""

    def _extraer_transportista(self) -> tuple[str, str]:
        seccion = self._slice_lines(
            r'Datos\s*del\s*Transportista',
            r'Datos\s*de\s*los\s*Conductores|Datos\s*del\s*Proveedor|Observaciones'
        )
        nombre, ruc = "", ""
        for line in seccion:
            if re.search(r'R\.\s*Social|Razon\s*Social|R\.S\.', line, re.IGNORECASE):
                val = re.sub(
                    r'R\.\s*Social\s*[:\s]*|Razon\s*Social\s*[:\s]*|R\.S\.\s*[:\s]*',
                    '', line, flags=re.IGNORECASE).strip()
                if val:
                    nombre = val
            if re.search(r'R\.U\.C', line, re.IGNORECASE):
                ruc = extraer_ruc_linea(line) or ruc
        return nombre, ruc

    def _extraer_conductor(self) -> tuple[str, str]:
        seccion = self._slice_lines(
            r'Datos\s*de\s*los\s*Conductores',
            r'Datos\s*del\s*Proveedor|Observaciones'
        )
        conductor, licencia = "", ""
        for line in seccion:
            m = re.search(
                r'Principal\s*[:\s]+(.+?)(?:\s+Licencia\s*[:\s]+([A-Z]\d{5,8}))?$',
                line, re.IGNORECASE)
            if m:
                conductor = m.group(1).strip()
                if m.group(2):
                    licencia = m.group(2)
                continue
            if re.search(r'Licencia\s*[:\s]+', line, re.IGNORECASE):
                lm = re.search(r'Licencia\s*[:\s]+([A-Z]\d{5,8})', line, re.IGNORECASE)
                if lm:
                    licencia = lm.group(1)
                continue
            if re.search(r'Principal\s*[:\s]+', line, re.IGNORECASE):
                val = re.sub(r'Principal\s*[:\s]+', '', line,
                             flags=re.IGNORECASE).strip()
                if val and len(val) > 5:
                    conductor = val
        return conductor, licencia

    def _extraer_proveedor(self) -> tuple[str, str]:
        seccion = self._slice_lines(r'Datos\s*del\s*Proveedor', r'Observaciones')
        texto_s = '\n'.join(seccion)
        fm = FOOTER_RE.search(texto_s)
        if fm:
            texto_s = texto_s[:fm.start()]
        seccion = texto_s.split('\n')

        doc, lineas_nombre = "", []
        for i, line in enumerate(seccion):
            m = re.search(r'R\.U\.C\.?\s*/\s*D\.N\.I\.?\s*[:\s]+(\d+)', line,
                          re.IGNORECASE)
            if m:
                doc = m.group(1)
                continue
            m = re.search(r'Raz[oó]n\s*Social\s*[:\s]+(.+)', line, re.IGNORECASE)
            if m:
                val = m.group(1).strip().lstrip(':').strip()
                if val and val != ':':
                    lineas_nombre.append((i, val))
                continue
            val = line.strip().lstrip(':').strip()
            if not val or len(val) < 5:
                continue
            if re.search(
                r'Datos\s*del\s*Proveedor|R\.U\.C|D\.N\.I|Raz[oó]n\s*Social|'
                r'Observaciones|N[°ºo]\s*registro|MTC',
                val, re.IGNORECASE
            ):
                continue
            if re.search(r'\d{8,}', val):
                continue
            if re.match(r'^[A-ZÁÉÍÓÚÑ\s,\.]+$', val, re.IGNORECASE) or \
               re.search(r'\b(S\.?A\.?C\.?|S\.?R\.?L\.?|E\.?I\.?R\.?L\.?)\b',
                         val, re.IGNORECASE):
                lineas_nombre.append((i, val))

        nombre = ""
        if lineas_nombre:
            partes = [lineas_nombre[0][1]]
            for k in range(1, len(lineas_nombre)):
                if lineas_nombre[k][0] - lineas_nombre[k - 1][0] <= 2:
                    partes.append(lineas_nombre[k][1])
                else:
                    break
            nombre = ' '.join(partes)

        if not doc:
            for line in seccion:
                doc = extraer_dni_linea(line) or extraer_ruc_linea(line)
                if doc:
                    break
        return nombre, doc

    def _extraer_placas(self) -> str:
        seccion = self._slice_lines(
            r'Datos\s*de\s*los\s*veh[íi]culos',
            r'Datos\s*de\s*los\s*Conductores|Datos\s*del\s*Transportista|'
            r'Datos\s*del\s*Traslado'
        )
        placas: list[str] = []
        for line in seccion:
            m = re.search(
                r'(?:Principal|Secundario)\s*(?:\d*)\s*[:\s]+.*?'
                r'N[úu]mero\s*de\s*placa\s*[:\s]+([A-Z0-9]{6})',
                line, re.IGNORECASE)
            if m:
                placas.append(m.group(1))
                continue
            m = re.search(r'N[úu]mero\s*de\s*placa\s*[:\s]+([A-Z0-9]{6})',
                          line, re.IGNORECASE)
            if m:
                placas.append(m.group(1))
        seen: set[str] = set()
        return '/'.join(p for p in placas if not (p in seen or seen.add(p)))  # type: ignore[func-returns-value]

    def _extraer_items(self) -> list[dict]:
        """
        Extrae ítems de 'Bienes por Transportar'.
        Variedad detectada por extraer_variedad que maneja 'HASS DESCARTE ORGANICA'.
        """
        seccion = self._slice_lines(
            r'Bienes\s*por\s*Transportar',
            r'Datos\s*del\s*Traslado|Datos\s*de\s*los\s*veh[íi]culos|'
            r'Modalidad\s*de\s*Traslado'
        )
        items: list[dict] = []
        i = 0
        while i < len(seccion):
            line = seccion[i].strip()
            if not line:
                i += 1
                continue
            if re.search(
                r'C[oó]digo|Descripci[óo]n|Detallada|Cantidad|Unidad|Medida|'
                r'Bien|SUNAT|Normalizado|Producto|N[°ºo]$|UM$',
                line, re.IGNORECASE
            ):
                i += 1
                continue

            # Línea de ítem real: empieza con número + "NO"
            if not re.match(r'^\s*\d+\s+NO\s+', line, re.IGNORECASE):
                i += 1
                continue

            # Para la variedad concatenamos la línea del ítem + línea siguiente
            # (donde puede aparecer "2 BINES LLENOS" pero también info relevante)
            texto_item = line
            if i + 1 < len(seccion) and not re.match(r'^\s*\d+\s+NO\s+', seccion[i + 1], re.IGNORECASE):
                texto_item = line + ' ' + seccion[i + 1].strip()

            var      = extraer_variedad(texto_item)
            cantidad = ""
            m_cant   = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', line)
            if m_cant:
                cantidad = m_cant.group(1).replace(',', '')

            # Buscar en líneas de detalle si no se encontró
            if var == "OTRO" or not cantidad:
                for j in range(i + 1, len(seccion)):
                    if re.match(r'^\s*\d+\s+', seccion[j]):
                        break
                    if var == "OTRO":
                        var = extraer_variedad(seccion[j])
                    if not cantidad:
                        mc = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', seccion[j])
                        if mc:
                            cantidad = mc.group(1).replace(',', '')

            if var != "OTRO" or cantidad:
                items.append({'variedad': var, 'cantidad': cantidad})
            i += 1

        # Fallback
        if not items:
            texto_s = '\n'.join(seccion)
            var = extraer_variedad(texto_s)
            mc  = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', texto_s)
            items.append({'variedad': var, 'cantidad': mc.group(1).replace(',', '') if mc else ''})

        return items

    def _extraer_zona(self) -> str:
        """
        Extrae la zona buscando primero en Observaciones (donde siempre aparece).
        Soporta: 'Zona: FRESCO-pronatur', 'Zona: 01 - Fresco', 'ZONA FRESCO', 'ZONA 4 …'
        NO captura texto del footer legal.
        """
        obs = self._extraer_seccion_texto(r'Observaciones')
        zona = _extraer_zona_de_observaciones(obs)
        if zona:
            return zona
        # Buscar también en el texto completo por si aparece fuera de Observaciones
        return _extraer_zona_de_observaciones(self.texto)

    @staticmethod
    def _limpiar_punto(valor: str) -> str:
        if not valor:
            return ""
        valor = re.sub(r'[^\x20-\x7EÁÉÍÓÚÑáéíóúñÜü.,:/\-0-9A-Za-z]', ' ', valor)
        return re.sub(r'\s+', ' ', valor).strip()

    def _extraer_puntos(self) -> tuple[str, str]:
        if self.ruta_pdf:
            pp, pl = _extraer_puntos_con_pdfplumber(self.ruta_pdf)
            if pp or pl:
                return self._limpiar_punto(pp), self._limpiar_punto(pl)

        idx_p = idx_l = -1
        for i, line in enumerate(self.lines):
            if re.search(r'Punto\s*(?:de\s*)?Partida', line, re.IGNORECASE):
                idx_p = i
            if re.search(r'Punto\s*(?:de\s*)?Llegada', line, re.IGNORECASE):
                idx_l = i

        if idx_p < 0 or idx_l < 0:
            return "", ""

        vp = re.sub(r'.*Punto\s*(?:de\s*)?Partida\s*[\s:：]+', '',
                    self.lines[idx_p], flags=re.IGNORECASE).strip()
        vl = re.sub(r'.*Punto\s*(?:de\s*)?Llegada\s*[\s:：]+', '',
                    self.lines[idx_l], flags=re.IGNORECASE).strip()

        intermedias = [
            self.lines[j].strip()
            for j in range(idx_p + 1, idx_l)
            if self.lines[j].strip() and
            not re.search(r'Punto\s*(?:de\s*)?Llegada', self.lines[j], re.IGNORECASE)
        ]

        p_partida = [vp] if vp else []
        p_llegada = [vl] if vl else []
        for k, ln in enumerate(intermedias, start=1):
            if k % 2 == 1:
                p_partida.append(ln)
            else:
                p_llegada.append(ln)

        for j in range(idx_l + 1, len(self.lines)):
            ln = self.lines[j].strip()
            if re.search(
                r'Motivo\s*de\s*Traslado|Datos\s*del\s*Destinatario|Bienes\s*por',
                ln, re.IGNORECASE
            ):
                break
            if ln:
                p_llegada.append(ln)

        return (self._limpiar_punto(' '.join(p_partida)),
                self._limpiar_punto(' '.join(p_llegada)))

    def _extraer_observaciones(self) -> str:
        sec = self._extraer_seccion_texto(r'Observaciones')
        sec = re.sub(r'^[\s:：]+', '', sec)
        return re.sub(r'\s+', ' ', sec).strip()

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def extraer(self) -> dict:
        datos: dict = {
            'fecha_emision':     self._extraer_fecha(),
            'numero_guia':       self._extraer_numero_guia(),
            'cliente':           "",
            'ruc_cliente':       "",
            'proveedor':         "",
            'ruc_proveedor':     "",
            'transportista':     "",
            'ruc_transportista': "",
            'conductor':         "",
            'licencia':          "",
            'placa':             self._extraer_placas(),
            'zona':              self._extraer_zona(),
            'p_partida':         "",
            'p_llegada':         "",
            'observaciones':     self._extraer_observaciones(),
            'items':             self._extraer_items(),
        }
        datos['cliente'],       datos['ruc_cliente']       = self._extraer_destinatario()
        datos['transportista'], datos['ruc_transportista'] = self._extraer_transportista()
        datos['conductor'],     datos['licencia']          = self._extraer_conductor()
        datos['proveedor'],     datos['ruc_proveedor']     = self._extraer_proveedor()
        datos['p_partida'],     datos['p_llegada']         = self._extraer_puntos()
        return datos