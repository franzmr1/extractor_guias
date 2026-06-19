"""Extractor específico para Guías de Remisión formato SUNAT."""
import re
from extractors_base import extraer_variedad, extraer_ruc_linea, normalizar_texto, limpiar_valor


class SunatExtractor:
    """Extractor robusto para guías descargadas del portal SUNAT."""

    FOOTER = "Esta es una representación impresa sin valor tributario"

    def __init__(self, texto):
        self.texto = normalizar_texto(texto)
        self.lines = self.texto.split('\n')

    def _extraer_seccion_texto(self, inicio_pat, fin_pat=None):
        """Devuelve texto entre dos etiquetas, truncando footer legal."""
        m = re.search(inicio_pat, self.texto, re.IGNORECASE)
        if not m:
            return ""
        ini_pos = m.end()
        sub = self.texto[ini_pos:]
        if fin_pat:
            fin_m = re.search(fin_pat, sub, re.IGNORECASE)
            if fin_m:
                sub = sub[:fin_m.start()]
        for footer in [self.FOOTER, "Puede verificarla utilizando su clave SOL"]:
            pos = sub.find(footer)
            if pos >= 0:
                sub = sub[:pos]
        return sub.strip()

    def _extraer_fecha(self):
        patrones = [
            r'Fecha\s*y\s*hora\s*de\s*emisi[óo]n\s*[:\s]+(\d{2}/\d{2}/\d{4})',
            r'(\d{2}/\d{2}/\d{4})\s*\d{2}:\d{2}\s*(?:AM|PM)',
            r'Fecha\s*de\s*emisi[óo]n\s*[:\s]+(\d{2}/\d{2}/\d{4})',
        ]
        for pat in patrones:
            m = re.search(pat, self.texto, re.IGNORECASE)
            if m:
                return m.group(1)
        return ""

    def _extraer_numero_guia(self):
        # Ej: N° EG07 - 00000191
        m = re.search(r'N[°ºo]?\s*([A-Z0-9]+\s*-\s*\d+)', self.texto, re.IGNORECASE)
        if m:
            return re.sub(r'\s+', '', m.group(1))
        return ""

    def _extraer_proveedor(self):
        """En SUNAT el remitente/proveedor está cerca de 'RUC N°'."""
        # Buscamos una línea con "RUC N°" y tomamos la empresa más cercana.
        for i, line in enumerate(self.lines):
            if re.search(r'RUC\s*N[°ºo]?', line, re.IGNORECASE):
                # Primero intentar la línea anterior
                for j in range(i - 1, max(-1, i - 5), -1):
                    cand = self.lines[j].strip()
                    if cand and len(cand) > 5:
                        if re.search(r'\b(S\.?A\.?C\.?|S\.?R\.?L\.?|S\.?A\.?|E\.?I\.?R\.?L\.?|LTD)\b', cand, re.IGNORECASE):
                            return cand, extraer_ruc_linea(line)
                # Luego intentar líneas siguientes
                for j in range(i + 1, min(len(self.lines), i + 5)):
                    cand = self.lines[j].strip()
                    if cand and len(cand) > 5:
                        if re.search(r'\b(S\.?A\.?C\.?|S\.?R\.?L\.?|S\.?A\.?|E\.?I\.?R\.?L\.?|LTD)\b', cand, re.IGNORECASE):
                            return cand, extraer_ruc_linea(line)
        # Fallback: primer RUC y empresa cercana
        ruc = ""
        for i, line in enumerate(self.lines):
            ruc = extraer_ruc_linea(line)
            if ruc:
                for j in range(i - 1, max(-1, i - 4), -1):
                    cand = self.lines[j].strip()
                    if len(cand) > 5 and re.search(r'\b(S\.?A\.?C\.?|S\.?R\.?L\.?|S\.?A\.?|E\.?I\.?R\.?L\.?)\b', cand, re.IGNORECASE):
                        return cand, ruc
        return "", ""

    def _extraer_cliente(self):
        """Devuelve (cliente, ruc_cliente)."""
        # El destinatario aparece luego de 'Datos del Destinatario'
        m = re.search(r'Datos\s*del\s*Destinatario\s*[:\s]+(.+?)(?:\n|$)', self.texto, re.IGNORECASE)
        if m:
            linea = m.group(1)
            ruc = extraer_ruc_linea(linea)
            nombre = re.sub(r'\b\d{11}\b', '', linea)
            nombre = re.sub(r'-?\s*REGISTRO.*$', '', nombre, flags=re.IGNORECASE)
            nombre = limpiar_valor(nombre)
            return nombre, ruc
        return "", ""

    def _extraer_transportista(self):
        """Devuelve (transportista, ruc_transportista)."""
        m = re.search(r'Datos\s*del\s*transportista\s*[:\s]+(.+?)(?:\n|$)', self.texto, re.IGNORECASE | re.DOTALL)
        if m:
            linea = m.group(1).split('\n')[0]
            ruc = extraer_ruc_linea(linea)
            nombre = re.sub(r'\b\d{11}\b', '', linea)
            nombre = re.sub(r'-?\s*REGISTRO.*$', '', nombre, flags=re.IGNORECASE)
            nombre = limpiar_valor(nombre)
            if nombre:
                return nombre, ruc
        # Fallback: buscar persona/empresa con RUC distinto a cliente/proveedor
        return "", ""

    def _extraer_conductor(self):
        conductor, licencia = "", ""
        # Limitamos la búsqueda a la sección de conductores para no confundir con vehículos
        seccion = self._extraer_seccion_texto(
            r'Datos\s*de\s*los\s*conductores',
            r'Observaciones'
        )
        for line in seccion.split('\n'):
            if re.search(r'Principal\s*[:\s]+', line, re.IGNORECASE):
                val = re.sub(r'.*Principal\s*[:\s]+', '', line, flags=re.IGNORECASE).strip()
                # Corta en "- DOCUMENTO" o similares
                val = re.split(r'\s+-\s+DOCUMENTO|\s+-\s+DNI|\s+-\s+REGISTRO', val, flags=re.IGNORECASE)[0]
                val = limpiar_valor(val)
                if val and len(val) > 5:
                    conductor = val
            # Licencia: tolera 'lincencia' (error tipográfico frecuente)
            lm = re.search(r'(?:licen[cs]ia|lincencia)\s*de\s*conducir\s*[:\s]+([A-Z]\d{5,8})', line, re.IGNORECASE)
            if lm:
                licencia = lm.group(1)
        return conductor, licencia

    def _extraer_placas(self):
        placas = []
        # Busca placas de 6 caracteres alfanuméricos asociadas a Principal/Secundario
        seccion = self._extraer_seccion_texto(r'Datos\s*de\s*los\s*veh[íi]culos', r'Datos\s*de\s*los\s*conductores|Datos\s*del\s*transportista')
        for line in seccion.split('\n'):
            if re.search(r'Principal', line, re.IGNORECASE):
                m = re.search(r'([A-Z0-9]{6})', line)
                if m:
                    placas.append(m.group(1))
            elif re.search(r'Secundario', line, re.IGNORECASE):
                m = re.search(r'([A-Z0-9]{6})', line)
                if m:
                    placas.append(m.group(1))
        # Si no se encontró nada, buscar cualquier placa de 6 chars cerca de "placa"
        if not placas:
            for line in seccion.split('\n'):
                if re.search(r'placa', line, re.IGNORECASE):
                    m = re.search(r'([A-Z0-9]{6})', line)
                    if m:
                        placas.append(m.group(1))
        return '/'.join(dict.fromkeys(placas))

    def _extraer_items(self):
        """Extrae items de la sección de bienes."""
        seccion = self._extraer_seccion_texto(
            r'Bienes\s*por\s*transportar',
            r'Datos\s*del\s*traslado|Datos\s*de\s*los\s*veh[íi]culos|Modalidad\s*de\s*Traslado'
        )
        lines = [l.strip() for l in seccion.split('\n') if l.strip()]
        items = []
        for i, line in enumerate(lines):
            if re.search(r'C[oó]digo|Descripci[óo]n|Detallada|Cantidad|Unidad|Medida|Bien|SUNAT|Normalizado|Producto|arancelaria|GTIN', line, re.IGNORECASE):
                continue
            var = extraer_variedad(line)
            if var == "OTRO":
                continue
            cantidad = ""
            m = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', line)
            if m:
                cantidad = m.group(1).replace(',', '')
            else:
                for j in range(i + 1, min(i + 4, len(lines))):
                    m = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', lines[j])
                    if m:
                        cantidad = m.group(1).replace(',', '')
                        break
            if cantidad or len(line) > 10:
                items.append({'variedad': var, 'cantidad': cantidad})
        if not items:
            m = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})', seccion)
            cant = m.group(1).replace(',', '') if m else ""
            var = extraer_variedad(seccion)
            items.append({'variedad': var, 'cantidad': cant})
        return items

    def _extraer_zona(self):
        m = re.search(r'ZONA\s+(\d+)\s*[:\-]?\s*([A-ZÁÉÍÓÚÑ\s]+?)(?:\n|$)', self.texto, re.IGNORECASE)
        if m:
            return f"ZONA {m.group(1)}: {m.group(2).strip()}"
        return ""

    @staticmethod
    def _limpiar_punto(valor):
        if not valor:
            return ""
        valor = re.sub(r'[^\x20-\x7EÁÉÍÓÚÑáéíóúñÜü.,:/\-0-9A-Za-z]', ' ', valor)
        return re.sub(r'\s+', ' ', valor).strip()

    def _extraer_puntos(self):
        p_partida, p_llegada = "", ""
        idx_partida = idx_llegada = -1
        for i, line in enumerate(self.lines):
            if re.search(r'Punto\s*de\s*Partida', line, re.IGNORECASE):
                idx_partida = i
            if re.search(r'Punto\s*de\s*llegada', line, re.IGNORECASE):
                idx_llegada = i

        if idx_partida >= 0:
            val = re.sub(r'.*Punto\s*de\s*Partida\s*[\s:：]+', '', self.lines[idx_partida], flags=re.IGNORECASE).strip()
            if not val and idx_partida + 1 < len(self.lines) and idx_partida + 1 != idx_llegada:
                val = self.lines[idx_partida + 1].strip()
            # Incluye también la siguiente línea si parece continuación (empieza con espacios/mayúsculas)
            if idx_partida + 1 < len(self.lines) and idx_partida + 1 != idx_llegada:
                siguiente = self.lines[idx_partida + 1].strip()
                if siguiente and not re.search(r'Fecha|Punto|MOTIVO|Datos', siguiente, re.IGNORECASE):
                    val = (val + ' ' + siguiente).strip()
            p_partida = self._limpiar_punto(val)

        if idx_llegada >= 0:
            val = re.sub(r'.*Punto\s*de\s*llegada\s*[\s:：]+', '', self.lines[idx_llegada], flags=re.IGNORECASE).strip()
            partes = [val] if val else []
            for j in range(idx_llegada + 1, len(self.lines)):
                ln = self.lines[j].strip()
                if re.search(r'Motivo\s*de\s*Traslado|Datos\s*del\s*Destinatario|Bienes\s*por', ln, re.IGNORECASE):
                    break
                if ln:
                    partes.append(ln)
            p_llegada = self._limpiar_punto(' '.join(partes))

        return p_partida, p_llegada

    def _extraer_observaciones(self):
        seccion = self._extraer_seccion_texto(r'Observaciones\s*[:\s]*')
        return re.sub(r'\s+', ' ', seccion).strip()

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
        datos['cliente'], datos['ruc_cliente'] = self._extraer_cliente()
        datos['proveedor'], datos['ruc_proveedor'] = self._extraer_proveedor()
        datos['transportista'], datos['ruc_transportista'] = self._extraer_transportista()
        datos['conductor'], datos['licencia'] = self._extraer_conductor()
        datos['p_partida'], datos['p_llegada'] = self._extraer_puntos()
        return datos
