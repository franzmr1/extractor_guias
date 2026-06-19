"""Extractor específico para Guías de Remisión formato CONTANET."""
import re
from extractors_base import (
    extraer_variedad, extraer_ruc_linea, extraer_dni_linea,
    normalizar_texto, limpiar_valor
)


def _extraer_puntos_con_pdfplumber(ruta_pdf):
    """Extrae puntos de partida/llegada usando coordenadas para mayor precisión."""
    try:
        import pdfplumber
    except ImportError:
        return None, None

    with pdfplumber.open(ruta_pdf) as pdf:
        page = pdf.pages[0]
        words = page.extract_words()

        # Encontrar posiciones de las etiquetas
        def buscar_palabra(palabra):
            for w in words:
                if palabra.lower() in w['text'].lower():
                    return w
            return None

        w_partida = buscar_palabra('PuntoPartida') or buscar_palabra('Punto de Partida')
        w_llegada = buscar_palabra('PuntoLLegada') or buscar_palabra('Punto de Llegada')
        if not w_partida or not w_llegada:
            return None, None

        y_partida = float(w_partida['top'])
        y_llegada = float(w_llegada['top'])
        y_medio = (y_partida + y_llegada) / 2

        # Umbral horizontal: palabras a la derecha de las etiquetas.
        x_min = max(float(w_partida['x0']), float(w_llegada['x0'])) + 60

        partida = []
        llegada = []
        for w in words:
            x = float(w['x0'])
            y = float(w['top'])
            txt = w['text']
            if x < x_min:
                continue
            if 'partida' in txt.lower() or 'llegada' in txt.lower() or txt == ':':
                continue
            # Solo palabras cercanas verticalmente a las etiquetas
            if y_partida - 15 < y < y_medio:
                partida.append((y, txt))
            elif y_medio <= y < y_llegada + 15:
                llegada.append((y, txt))

        # Ordenar por posición vertical y unir
        partida = ' '.join([t for _, t in sorted(partida, key=lambda x: x[0])])
        llegada = ' '.join([t for _, t in sorted(llegada, key=lambda x: x[0])])
        return partida, llegada


class ContanetExtractor:
    """Extractor robusto para guías generadas desde ERP CONTANET."""

    FOOTER = "Esta es una representacion impresa sin valor tributario"

    def __init__(self, texto, ruta_pdf=None):
        self.texto = normalizar_texto(texto)
        self.lines = self.texto.split('\n')
        self.ruta_pdf = ruta_pdf

    # ------------------------------------------------------------------
    # Helpers de posición y secciones
    # ------------------------------------------------------------------
    def _idx(self, patron, inicio=0):
        """Retorna el índice de línea donde aparece el patrón, o -1."""
        rx = re.compile(patron, re.IGNORECASE)
        for i, line in enumerate(self.lines):
            if i < inicio:
                continue
            if rx.search(line):
                return i
        return -1

    def _slice_lines(self, patron_inicio, patron_fin=None, default_fin=None):
        """Devuelve las líneas comprendidas entre dos patrones (sin incluirlos)."""
        ini = self._idx(patron_inicio)
        if ini < 0:
            return []
        if patron_fin:
            fin = self._idx(patron_fin, inicio=ini + 1)
        else:
            fin = -1
        if fin < 0:
            fin = default_fin if default_fin is not None else len(self.lines)
        return self.lines[ini + 1:fin]

    def _extraer_seccion_texto(self, inicio_pat, fin_pat=None):
        """Devuelve el texto plano después de la etiqueta inicio, truncando footer legal."""
        m = re.search(inicio_pat, self.texto, re.IGNORECASE)
        if not m:
            return ""
        ini_pos = m.end()
        sub = self.texto[ini_pos:]
        if fin_pat:
            fin_m = re.search(fin_pat, sub, re.IGNORECASE)
            if fin_m:
                sub = sub[:fin_m.start()]
        # Trunca footer legal si aparece (regex flexible sin tildes)
        m = re.search(r'Esta\s+es\s+una\s+representaci\s*[óo]?\s*n\s+impresa', sub, re.IGNORECASE)
        if m:
            sub = sub[:m.start()]
        m = re.search(r'Puede\s+verificarla\s+utilizando\s+su\s+clave\s+SOL', sub, re.IGNORECASE)
        if m:
            sub = sub[:m.start()]
        return sub.strip()

    @staticmethod
    def _linea_con_etiqueta(lineas, etiqueta):
        """Busca la primera línea que contenga la etiqueta y la devuelve limpia."""
        rx = re.compile(etiqueta, re.IGNORECASE)
        for line in lineas:
            if rx.search(line):
                return line
        return ""

    # ------------------------------------------------------------------
    # Extracción campo a campo
    # ------------------------------------------------------------------
    def _extraer_fecha(self):
        patrones = [
            r'Fecha\s*y\s*Hora\s*de\s*emision\s*[:\s]+(\d{2}/\d{2}/\d{4})',
            r'Fecha\s*y\s*hora\s*de\s*emisi[óo]n\s*[:\s]+(\d{2}/\d{2}/\d{4})',
            r'(\d{2}/\d{2}/\d{4})\s*\d{2}:\d{2}:\d{2}',
        ]
        for pat in patrones:
            m = re.search(pat, self.texto, re.IGNORECASE)
            if m:
                return m.group(1)
        return ""

    def _extraer_numero_guia(self):
        patrones = [
            r'N[°ºo]?\s*([A-Z]\d{3}\s*-\s*\d+)',
            r'N[°ºo]?\s*([A-Z0-9]+\s*-\s*\d+)',
        ]
        for pat in patrones:
            m = re.search(pat, self.texto, re.IGNORECASE)
            if m:
                return re.sub(r'\s+', '', m.group(1))
        return ""

    def _extraer_destinatario(self):
        """Devuelve (cliente, ruc_cliente)."""
        # Buscamos la línea con la etiqueta; el nombre y RUC pueden estar
        # en la misma línea o en la siguiente.
        for i, line in enumerate(self.lines):
            if re.search(r'Datos\s*del\s*Destinatario', line, re.IGNORECASE):
                # Limpia la etiqueta y toma el resto
                resto = re.sub(r'Datos\s*del\s*Destinatario\s*[:\s]*', '', line, flags=re.IGNORECASE).strip()
                ruc = extraer_ruc_linea(resto) or extraer_ruc_linea(self.lines[i + 1]) if i + 1 < len(self.lines) else ""
                if not ruc and i + 1 < len(self.lines):
                    ruc = extraer_ruc_linea(self.lines[i + 1])
                nombre = resto
                # Si el RUC está en la misma línea, lo quitamos del nombre
                nombre = re.sub(r'\b\d{11}\b', '', nombre).strip()
                nombre = re.sub(r'R\.?U\.?C\.?\s*[:\s]*', '', nombre, flags=re.IGNORECASE).strip()
                nombre = re.sub(r'-\s*REGISTRO.*$', '', nombre, flags=re.IGNORECASE).strip()
                if len(nombre) > 3:
                    return nombre, ruc
                # Si no hay nombre en la misma línea, buscar en las siguientes
                for j in range(i + 1, min(i + 4, len(self.lines))):
                    cand = self.lines[j].strip()
                    if cand and not re.search(r'Datos\s*del', cand, re.IGNORECASE):
                        cand_ruc = extraer_ruc_linea(cand)
                        cand_nombre = re.sub(r'\b\d{11}\b', '', cand).strip()
                        cand_nombre = re.sub(r'R\.?U\.?C\.?\s*[:\s]*', '', cand_nombre, flags=re.IGNORECASE).strip()
                        if cand_ruc:
                            return cand_nombre, cand_ruc
        return "", ""

    def _extraer_transportista(self):
        """Devuelve (transportista, ruc_transportista)."""
        seccion = self._slice_lines(
            r'Datos\s*del\s*Transportista',
            r'Datos\s*de\s*los\s*Conductores|Datos\s*del\s*Proveedor|Observaciones'
        )
        nombre, ruc = "", ""
        for line in seccion:
            if re.search(r'R\.\s*Social|Razon\s*Social|R\.S\.', line, re.IGNORECASE):
                val = re.sub(r'R\.\s*Social\s*[:\s]*|Razon\s*Social\s*[:\s]*|R\.S\.\s*[:\s]*', '', line, flags=re.IGNORECASE).strip()
                if val:
                    nombre = val
            if re.search(r'R\.U\.C', line, re.IGNORECASE):
                ruc = extraer_ruc_linea(line) or ruc
        return nombre, ruc

    def _extraer_conductor(self):
        """Devuelve (conductor, licencia)."""
        seccion = self._slice_lines(
            r'Datos\s*de\s*los\s*Conductores',
            r'Datos\s*del\s*Proveedor|Observaciones'
        )
        conductor, licencia = "", ""
        for line in seccion:
            m = re.search(r'Principal\s*[:\s]+(.+?)(?:\s+Licencia\s*[:\s]+([A-Z]\d{5,8}))?$', line, re.IGNORECASE)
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
                val = re.sub(r'Principal\s*[:\s]+', '', line, flags=re.IGNORECASE).strip()
                if val and len(val) > 5:
                    conductor = val
        return conductor, licencia

    def _extraer_proveedor(self):
        """Devuelve (proveedor, ruc_dni_proveedor)."""
        seccion = self._slice_lines(
            r'Datos\s*del\s*Proveedor',
            r'Observaciones'
        )
        # Truncar si aparece el footer legal
        texto_seccion = '\n'.join(seccion)
        m = re.search(r'Esta\s+es\s+una\s+representaci\s*[óo]?\s*n\s+impresa', texto_seccion, re.IGNORECASE)
        if m:
            texto_seccion = texto_seccion[:m.start()]
            seccion = texto_seccion.split('\n')
        doc, nombre = "", ""
        lineas_nombre = []

        for i, line in enumerate(seccion):
            m = re.search(r'R\.U\.C\.?\s*/\s*D\.N\.I\.?\s*[:\s]+(\d+)', line, re.IGNORECASE)
            if m:
                doc = m.group(1)
                continue

            # Línea con etiqueta Razón Social
            m = re.search(r'Raz[oó]n\s*Social\s*[:\s]+(.+)', line, re.IGNORECASE)
            if m:
                val = m.group(1).strip().lstrip(':').strip()
                if val and val != ':':
                    lineas_nombre.append((i, val))
                continue

            # Líneas sin etiqueta que parezcan nombre o empresa
            val = line.strip().lstrip(':').strip()
            if not val or len(val) < 5:
                continue
            # Ignorar etiquetas y líneas numéricas
            if re.search(r'Datos\s*del\s*Proveedor|R\.U\.C|D\.N\.I|Raz[oó]n\s*Social|Observaciones|N[°ºo]\s*registro|MTC', val, re.IGNORECASE):
                continue
            if re.search(r'\d{8,}', val):
                continue
            # Es persona o empresa
            if re.match(r'^[A-ZÁÉÍÓÚÑ\s,\.]+$', val, re.IGNORECASE) or \
               re.search(r'\b(S\.?A\.?C\.?|S\.?R\.?L\.?|S\.?A\.?|E\.?I\.?R\.?L\.?)\b', val, re.IGNORECASE):
                lineas_nombre.append((i, val))

        # Unir líneas consecutivas o cercanas de nombre
        if lineas_nombre:
            partes = [lineas_nombre[0][1]]
            for k in range(1, len(lineas_nombre)):
                if lineas_nombre[k][0] - lineas_nombre[k - 1][0] <= 2:
                    partes.append(lineas_nombre[k][1])
                else:
                    break
            nombre = ' '.join(partes)

        # Fallback doc
        if not doc:
            for line in seccion:
                doc = extraer_dni_linea(line) or extraer_ruc_linea(line)
                if doc:
                    break

        return nombre, doc

    def _extraer_placas(self):
        placas = []
        seccion = self._slice_lines(
            r'Datos\s*de\s*los\s*veh[íi]culos',
            r'Datos\s*de\s*los\s*Conductores|Datos\s*del\s*Transportista|Datos\s*del\s*Traslado'
        )
        for line in seccion:
            m = re.search(r'(?:Principal|Secundario)\s*(?:\d*)\s*[:\s]+.*?N[úu]mero\s*de\s*placa\s*[:\s]+([A-Z0-9]{6})', line, re.IGNORECASE)
            if m:
                placas.append(m.group(1))
                continue
            m = re.search(r'N[úu]mero\s*de\s*placa\s*[:\s]+([A-Z0-9]{6})', line, re.IGNORECASE)
            if m:
                placas.append(m.group(1))
        # Eliminamos duplicados preservando orden
        vistas = set()
        resultado = []
        for p in placas:
            if p not in vistas:
                vistas.add(p)
                resultado.append(p)
        return '/'.join(resultado)

    def _extraer_items(self):
        """Extrae items de la sección 'Bienes por Transportar' respetando número de ítem.

        Las líneas de detalle sin número de ítem (p. ej. "44 bines") se consideran
        observaciones del ítem anterior y no generan fila propia.
        """
        seccion = self._slice_lines(
            r'Bienes\s*por\s*Transportar',
            r'Datos\s*del\s*Traslado|Datos\s*de\s*los\s*veh[íi]culos|Modalidad\s*de\s*Traslado'
        )
        items = []
        i = 0
        while i < len(seccion):
            line = seccion[i].strip()
            if not line:
                i += 1
                continue

            # Ignorar encabezados de tabla
            if re.search(r'C[oó]digo|Descripci[óo]n|Detallada|Cantidad|Unidad|Medida|Bien|SUNAT|Normalizado|Producto|N[°ºo]$|UM$', line, re.IGNORECASE):
                i += 1
                continue

            # Solo líneas de ítem de la tabla (número + NO + descripción) generan fila.
            # Requerir "NO" evita que "44 bines" se confunda con un ítem número 44.
            m_item = re.match(r'^\s*(\d+)\s+NO\s+', line, re.IGNORECASE)
            if not m_item:
                i += 1
                continue

            # Extraer variedad y cantidad de la línea del ítem
            var = extraer_variedad(line)
            cantidad = ""
            m_cant = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', line)
            if m_cant:
                cantidad = m_cant.group(1).replace(',', '')

            # Si la variedad no está en la línea del ítem, buscar en detalles siguientes
            if var == "OTRO":
                for j in range(i + 1, len(seccion)):
                    if re.match(r'^\s*\d+\s+', seccion[j]):
                        break
                    var = extraer_variedad(seccion[j])
                    if var != "OTRO":
                        break

            # Buscar cantidad en detalles si no se encontró en la línea del ítem
            if not cantidad:
                for j in range(i + 1, len(seccion)):
                    if re.match(r'^\s*\d+\s+', seccion[j]):
                        break
                    m_cant = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', seccion[j])
                    if m_cant:
                        cantidad = m_cant.group(1).replace(',', '')
                        break

            if var != "OTRO" or cantidad:
                items.append({'variedad': var, 'cantidad': cantidad})
            i += 1

        if not items:
            texto_seccion = '\n'.join(seccion)
            var = extraer_variedad(texto_seccion)
            m = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', texto_seccion)
            cant = m.group(1).replace(',', '') if m else ""
            items.append({'variedad': var, 'cantidad': cant})
        return items

    def _extraer_zona(self):
        # Zona explícita tipo "ZONA 1: MOTUPE"
        m = re.search(r'ZONA\s+(\d+)\s*[:\-]?\s*([A-ZÁÉÍÓÚÑ\s]+?)(?:\n|$)', self.texto, re.IGNORECASE)
        if m:
            return f"ZONA {m.group(1)}: {m.group(2).strip()}"
        return ""

    @staticmethod
    def _limpiar_punto(valor):
        """Elimina caracteres de control/reemplazo y normaliza espacios."""
        if not valor:
            return ""
        # Reemplaza cualquier caracter no imprimible o de reemplazo por espacio
        valor = re.sub(r'[^\x20-\x7EÁÉÍÓÚÑáéíóúñÜü.,:/\-0-9A-Za-z]', ' ', valor)
        valor = re.sub(r'\s+', ' ', valor).strip()
        return valor

    def _extraer_puntos(self):
        """Extrae puntos de partida y llegada manejando direcciones multilínea."""
        # Si tenemos la ruta, usamos coordenadas (más preciso)
        if self.ruta_pdf:
            pp, pl = _extraer_puntos_con_pdfplumber(self.ruta_pdf)
            if pp or pl:
                return self._limpiar_punto(pp), self._limpiar_punto(pl)

        p_partida, p_llegada = [], []
        idx_partida = idx_llegada = -1
        for i, line in enumerate(self.lines):
            if re.search(r'Punto\s*(?:de\s*)?Partida', line, re.IGNORECASE):
                idx_partida = i
            if re.search(r'Punto\s*(?:de\s*)?Llegada', line, re.IGNORECASE):
                idx_llegada = i

        if idx_partida < 0 or idx_llegada < 0:
            return "", ""

        # Valor en la misma línea de la etiqueta (ej. "PuntoPartida : PJ. JOSE...")
        val_partida_linea = re.sub(r'.*Punto\s*(?:de\s*)?Partida\s*[\s:：]+', '', self.lines[idx_partida], flags=re.IGNORECASE).strip()
        val_llegada_linea = re.sub(r'.*Punto\s*(?:de\s*)?Llegada\s*[\s:：]+', '', self.lines[idx_llegada], flags=re.IGNORECASE).strip()

        # Líneas intermedias no vacías entre las dos etiquetas
        intermedias = []
        for j in range(idx_partida + 1, idx_llegada):
            ln = self.lines[j].strip()
            if ln and not re.search(r'Punto\s*(?:de\s*)?Llegada', ln, re.IGNORECASE):
                intermedias.append(ln)

        # Líneas de partida que aparecen *antes* de la etiqueta (primera línea del valor)
        for j in range(max(0, idx_partida - 2), idx_partida):
            ln = self.lines[j].strip()
            if ln and not re.search(r'Fecha\s*de\s*traslado|Punto\s*(?:de\s*)?Partida', ln, re.IGNORECASE):
                p_partida.append(ln)

        # El valor en la misma línea de PuntoPartida cuenta como primera línea de partida
        if val_partida_linea:
            p_partida.append(val_partida_linea)

        # Las líneas intermedias se alternan: impar (1ª, 3ª...) -> partida, par -> llegada
        for k, ln in enumerate(intermedias, start=1):
            if k % 2 == 1:
                p_partida.append(ln)
            else:
                p_llegada.append(ln)

        # El valor en la misma línea de PuntoLLegada cuenta como primera línea de llegada
        if val_llegada_linea:
            p_llegada.append(val_llegada_linea)

        # Líneas después de PuntoLLegada hasta el siguiente bloque
        for j in range(idx_llegada + 1, len(self.lines)):
            ln = self.lines[j].strip()
            if re.search(r'Motivo\s*de\s*Traslado|Datos\s*del\s*Destinatario|Bienes\s*por', ln, re.IGNORECASE):
                break
            if ln:
                p_llegada.append(ln)

        return self._limpiar_punto(' '.join(p_partida)), self._limpiar_punto(' '.join(p_llegada))

    def _extraer_observaciones(self):
        """Extrae todo el contenido después de 'Observaciones' hasta el footer."""
        seccion = self._extraer_seccion_texto(r'Observaciones')
        # Si la primera línea es solo ':' la quitamos
        seccion = re.sub(r'^[\s:：]+', '', seccion)
        # Normalizamos espacios pero respetamos contenido completo
        seccion = re.sub(r'\s+', ' ', seccion).strip()
        return seccion

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------
    def extraer(self):
        datos = {
            'fecha_emision': self._extraer_fecha(),
            'numero_guia': self._extraer_numero_guia(),
            'cliente': "",
            'ruc_cliente': "",
            'proveedor': "",
            'ruc_proveedor': "",
            'transportista': "",
            'ruc_transportista': "",
            'conductor': "",
            'licencia': "",
            'placa': self._extraer_placas(),
            'zona': self._extraer_zona(),
            'p_partida': "",
            'p_llegada': "",
            'observaciones': self._extraer_observaciones(),
            'items': self._extraer_items(),
        }
        datos['cliente'], datos['ruc_cliente'] = self._extraer_destinatario()
        datos['transportista'], datos['ruc_transportista'] = self._extraer_transportista()
        datos['conductor'], datos['licencia'] = self._extraer_conductor()
        datos['proveedor'], datos['ruc_proveedor'] = self._extraer_proveedor()
        datos['p_partida'], datos['p_llegada'] = self._extraer_puntos()
        return datos
