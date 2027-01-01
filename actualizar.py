import csv
import io
import json
import os
import re
import time
import unicodedata
import datetime
import requests

ICS_URL = "https://laestanteriaoculta.es/lanzamientos/manga/calendario.ics"
PORTADAS_FILE = "portadas.json"

REGLAS_EDITORIALES = [
    ("planeta", "Planeta Comics"),
    ("norma", "Norma Editorial"),
    ("ivrea", "Editorial Ivrea"),
    ("milky way", "Milky Way Ediciones"),
    ("panini", "Panini Manga"),
    ("distrito", "Distrito Manga"),
    ("arechi", "Arechi Manga"),
    ("devir", "Devir Manga"),
    ("pika", "Pika Ediciones"),
    ("tomodomo", "Ediciones Tomodomo"),
    ("fandogamia", "Fandogamia Editorial"),
    ("sekai", "Sekai Editorial"),
    ("kitsune", "Kitsune Manga"),
    ("babylon", "Ediciones Babylon"),
    ("hidra", "Hidra Manga"),
    ("moztros", "Moztros"),
    ("ooso", "Ooso Comics"),
    ("kibook", "Kibook Ediciones"),
    ("reservoir", "Reservoir Books"),
    ("mangaline", "MangaLine Ediciones"),
    ("letrablanka", "LetraBlanka"),
    ("tsubaki", "Tsubaki Cómics"),
    ("gtm", "GTM Ediciones"),
    ("catway", "Catway Edicions"),
    ("yisus", "Editorial Yisus"),
    ("bang", "Bang Ediciones"),
    ("nuevo nueve", "Nuevo Nueve Editores"),
    ("astiberri", "Astiberri Ediciones"),
    ("satori", "Satori Ediciones"),
    ("ecc", "ECC Ediciones"),
    ("quaterni", "Quaterni"),
    ("tengu", "Tengu Ediciones"),
    ("kodai", "Editorial Kodai"),
    ("monogatari", "Monogatari Novels"),
    ("heroes de papel", "Heroes de Papel"),
]

def normalizar(texto: str) -> str:
    texto = (texto or "").lower().strip()
    texto = texto.replace("×", " x ")
    texto = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    texto = re.sub(r"\((devir|norma|planeta|tomos)\)", "", texto)
    texto = texto.replace("&", " ")
    texto = re.sub(r"\band\b", " ", texto)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()

def limpiar_busqueda(titulo: str) -> str:
    t = re.sub(r"\(.*?\)", "", titulo or "").strip()
    t = re.sub(r"\s+", " ", t)
    return t or titulo

def coincide_algo(buscado: str, encontrado: str) -> bool:
    palabras = [p for p in normalizar(buscado).split() if len(p) > 2]
    enc_norm = normalizar(encontrado)
    if not palabras:
        return True
    return any(p in enc_norm for p in palabras)

def parsear_titulo_y_tomo(summary: str):
    limpio = summary.strip()
    limpio = re.sub(r"\s*\((sh[ôo]jo|sh[ôo]nen|seinen|josei|kodomo|yuri|bl|manga)\)\s*$", "", limpio, flags=re.IGNORECASE)

    m = re.search(r"^(.*?)[,\s]+(?:n[º°o]\.?|vol\.?|#)\s*0*(\d{1,3})(?:/\d+)?(?:\s+.*)?$", limpio, re.IGNORECASE)
    if m:
        serie = re.sub(r"[,:\-–—.]+$", "", m.group(1)).strip()
        return serie, int(m.group(2))

    m2 = re.search(r"^(.*?)[,\s]+0*(\d{1,3})\s*$", limpio)
    if m2:
        serie = re.sub(r"[,:\-–—.]+$", "", m2.group(1)).strip()
        return serie, int(m2.group(2))

    return limpio, 1

def extraer_editorial_y_precio(texto_extra: str, summary: str):
    combinado = f"{summary}\n{texto_extra}"
    pvp = 0.0
    m_precio = re.search(r"(\d+[.,]\d{2})\s*€", combinado)
    if m_precio:
        pvp = round(float(m_precio.group(1).replace(",", ".")), 2)

    editorial = "Otra Editorial"
    combinado_norm = normalizar(combinado)
    for patron, nombre_oficial in REGLAS_EDITORIALES:
        if re.search(r"\b" + re.escape(patron) + r"\b", combinado_norm):
            editorial = nombre_oficial
            break

    return editorial, pvp

def cargar_portadas_cache():
    if os.path.exists(PORTADAS_FILE):
        try:
            with open(PORTADAS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}

def buscar_jikan(titulo_q: str):
    try:
        r = requests.get("https://api.jikan.moe/v4/manga", params={"q": titulo_q, "limit": 1}, timeout=8)
        if r.status_code == 429:
            time.sleep(3)
            r = requests.get("https://api.jikan.moe/v4/manga", params={"q": titulo_q, "limit": 1}, timeout=8)
        if r.status_code == 200:
            items = r.json().get("data") or []
            if items:
                jpg = (items[0].get("images") or {}).get("jpg") or {}
                return jpg.get("large_image_url") or jpg.get("image_url")
    except Exception:
        pass
    return None

def buscar_apple_books_es(titulo_q: str):
    try:
        r = requests.get(
            "https://itunes.apple.com/search",
            params={"term": titulo_q, "country": "es", "media": "ebook", "limit": 2},
            timeout=6,
        )
        if r.status_code == 200:
            for item in r.json().get("results", []):
                nombre = item.get("trackName", "")
                art = item.get("artworkUrl100")
                if art and coincide_algo(titulo_q, nombre):
                    return art.replace("100x100bb", "400x400bb")
    except Exception:
        pass
    return None

def buscar_kitsu(titulo_q: str):
    try:
        r = requests.get(
            "https://kitsu.io/api/edge/manga",
            params={"filter[text]": titulo_q, "page[limit]": 1},
            headers={"Accept": "application/vnd.api+json"},
            timeout=6,
        )
        if r.status_code == 200:
            items = r.json().get("data") or []
            if items:
                poster = (items[0].get("attributes") or {}).get("posterImage") or {}
                return poster.get("large") or poster.get("medium") or poster.get("original")
    except Exception:
        pass
    return None

def buscar_google_books(titulo_q: str):
    try:
        r = requests.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": f"{titulo_q} manga", "langRestrict": "es", "maxResults": 3},
            timeout=6,
        )
        if r.status_code in (429, 403):
            return None, True
        if r.status_code == 200:
            for item in r.json().get("items", []):
                info = item.get("volumeInfo", {})
                links = info.get("imageLinks", {})
                url = links.get("thumbnail") or links.get("smallThumbnail")
                if url and coincide_algo(titulo_q, info.get("title", "")):
                    return url.replace("http://", "https://").replace("&edge=curl", ""), False
    except Exception:
        pass
    return None, False

def buscar_anilist(titulo_q: str):
    query = """
    query ($search: String) {
      Media(search: $search, type: MANGA, sort: SEARCH_MATCH) {
        coverImage { large medium }
      }
    }
    """
    try:
        r = requests.post("https://graphql.anilist.co", json={"query": query, "variables": {"search": titulo_q}}, timeout=8)
        if r.status_code == 429:
            espera = min(int(r.headers.get("Retry-After", "5") or 5), 12)
            time.sleep(espera + 1)
            r = requests.post("https://graphql.anilist.co", json={"query": query, "variables": {"search": titulo_q}}, timeout=8)
        if r.status_code == 200:
            media = (r.json().get("data") or {}).get("Media")
            if media and media.get("coverImage"):
                return media["coverImage"].get("large") or media["coverImage"].get("medium")
    except Exception:
        pass
    return None

def descargar_novedades():
    r = requests.get(ICS_URL, headers={"User-Agent": "MangaTrackBot/1.0"}, timeout=25)
    r.raise_for_status()
    contenido = re.sub(r"\r?\n[ \t]", "", r.text)
    eventos_raw = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", contenido, re.DOTALL)

    resultados, vistas = [], set()
    id_counter = 1000

    for ev in eventos_raw:
        m_sum = re.search(r"SUMMARY:(.*)", ev)
        m_dt = re.search(r"DTSTART(?:;[^:]*)?:(\d{8})", ev)
        m_desc = re.search(r"DESCRIPTION:(.*)", ev)
        m_cat = re.search(r"CATEGORIES:(.*)", ev)
        m_loc = re.search(r"LOCATION:(.*)", ev)
        if not (m_sum and m_dt):
            continue

        limpiar_ics = lambda m: m.group(1).replace("\\,", ",").replace("\\;", ";").replace("\\n", "\n").strip() if m else ""
        summary = limpiar_ics(m_sum)
        extra = "\n".join([limpiar_ics(m_desc), limpiar_ics(m_cat), limpiar_ics(m_loc)])
        f = m_dt.group(1)
        fecha_iso = f"{f[:4]}-{f[4:6]}-{f[6:8]}"

        serie, num_tomo = parsear_titulo_y_tomo(summary)
        editorial, pvp = extraer_editorial_y_precio(extra, summary)

        clave_unica = (normalizar(serie), num_tomo, fecha_iso)
        if clave_unica in vistas:
            continue
        vistas.add(clave_unica)

        id_counter += 1
        resultados.append({
            "id": id_counter, "serie_id": None, "serie": serie, "editorial": editorial,
            "tomo": num_tomo, "fecha": fecha_iso, "pvp": pvp,
            "pvp5": round(pvp * 0.95, 2) if pvp else 0.0, "tengo": False, "estado": "programado", "img": ""
        })

    resultados.sort(key=lambda x: (x["fecha"], x["editorial"], x["serie"]))
    return resultados

def leer_google_sheet_series():
    gs_url = os.environ.get("GSHEET_URL", "").strip()
    if not gs_url:
        print("AVISO: No hay GSHEET_URL configurada en GitHub Secrets.")
        return {}
    m_id = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", gs_url)
    if not m_id:
        return {}
    sheet_id = m_id.group(1)
    m_gid = re.search(r"[#&?]gid=(\d+)", gs_url)
    gid_param = f"&gid={m_gid.group(1)}" if m_gid else ""
    csv_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv{gid_param}"

    r = requests.get(csv_url, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"

    if "<html" in r.text[:300].lower():
        print("AVISO: Google Sheet devolvió login. Pon 'Cualquier persona con el enlace (Lector)'.")
        return {}

    mis_series = {}
    for row in csv.DictReader(io.StringIO(r.text)):
        titulo, pvp_val, portada_manual = "", 0.0, ""
        for k, v in row.items():
            kn = normalizar(k)
            if kn == "manga":
                titulo = (v or "").strip()
            elif kn == "pvp":
                try:
                    pvp_val = float(str(v or "0").replace(",", ".").strip())
                except ValueError:
                    pvp_val = 0.0
            elif "portada" in kn:
                portada_manual = (v or "").strip()
        if titulo:
            mis_series[normalizar(titulo)] = {"titulo": titulo, "pvp": pvp_val, "portada": portada_manual}
    print(f"Series leídas de tu Google Sheet: {len(mis_series)}")
    return mis_series

def actualizar_portadas(novedades, mis_series, portadas_cache):
    for clave, info in mis_series.items():
        if info.get("portada"):
            portadas_cache[clave] = info["portada"]

    pendientes, vistos = [], set()
    for c, info in mis_series.items():
        if c and c not in vistos:
            vistos.add(c)
            pendientes.append((c, info["titulo"]))
    for n in novedades:
        c = normalizar(n["serie"])
        if c and c not in vistos:
            vistos.add(c)
            pendientes.append((c, n["serie"]))

    gb_fallos, gb_desactivado = 0, False
    stats = {"jikan": 0, "apple": 0, "kitsu": 0, "google": 0, "anilist": 0, "sin": []}
    inicio = time.time()

    for clave, titulo in pendientes:
        if portadas_cache.get(clave):
            continue
        if (time.time() - inicio) > 480:
            print("Límite de 8 min alcanzado.")
            break

        q = limpiar_busqueda(titulo)
        q_alt = q.split(" - ")[-1].strip() if " - " in q else q
        url = None

        # 1. Jikan (MAL)
        url = buscar_jikan(q)
        if not url and q_alt != q:
            time.sleep(0.5)
            url = buscar_jikan(q_alt)
        time.sleep(0.75)
        if url:
            stats["jikan"] += 1

        # 2. Apple Books España (ideal para títulos traducidos al español)
        if not url:
            url = buscar_apple_books_es(q)
            if url:
                stats["apple"] += 1

        # 3. Kitsu
        if not url:
            url = buscar_kitsu(q_alt)
            if url:
                stats["kitsu"] += 1

        # 4. Google Books ES
        if not url and not gb_desactivado:
            url, blq = buscar_google_books(q)
            if blq:
                gb_fallos += 1
                if gb_fallos >= 4:
                    gb_desactivado = True
            else:
                gb_fallos = 0
            if url:
                stats["google"] += 1

        # 5. AniList (1 intento respetando límite)
        if not url:
            url = buscar_anilist(q_alt)
            time.sleep(2.1)
            if url:
                stats["anilist"] += 1

        if url:
            portadas_cache[clave] = url
        else:
            stats["sin"].append(titulo)

    print(f"Nuevas -> Jikan: {stats['jikan']} | AppleES: {stats['apple']} | Kitsu: {stats['kitsu']} | Google: {stats['google']} | AniList: {stats['anilist']} | Faltan: {len(stats['sin'])}")
    if stats["sin"]:
        print("Sin portada:", stats["sin"][:15])

    for n in novedades:
        n["img"] = portadas_cache.get(normalizar(n["serie"]), "")

    return portadas_cache

def enviar_telegram_si_configurado(novedades, mis_series):
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tg_token and tg_chat and mis_series):
        return

    hoy = datetime.date.today()
    lunes = hoy - datetime.timedelta(days=hoy.weekday())
    domingo = lunes + datetime.timedelta(days=6)
    lunes_iso, domingo_iso = lunes.isoformat(), domingo.isoformat()

    esta_semana = [n for n in novedades if lunes_iso <= n["fecha"] <= domingo_iso]
    mis_lanzamientos, estrenos = [], []

    for n in esta_semana:
        ns = normalizar(n["serie"])
        if ns in mis_series:
            pvp = n["pvp"] if n["pvp"] > 0 else mis_series[ns]["pvp"]
            pvp5 = round(pvp * 0.95, 2) if pvp else 0.0
            mis_lanzamientos.append({**n, "pvp": pvp, "pvp5": pvp5})
        elif n["tomo"] == 1:
            estrenos.append(n)

    lineas = [f"📚 *MANGA ESTA SEMANA ({lunes.strftime('%d/%m')} - {domingo.strftime('%d/%m')})*\n"]
    if mis_lanzamientos:
        tot = sum(x["pvp"] for x in mis_lanzamientos)
        tot5 = sum(x["pvp5"] for x in mis_lanzamientos)
        lineas.append(f"💶 *Tus series ({len(mis_lanzamientos)} tomos):*")
        for x in mis_lanzamientos:
            precio_txt = f"{x['pvp5']:.2f} €" if x["pvp5"] > 0 else "PVP pdte"
            lineas.append(f"• {x['serie']} #{x['tomo']} ({x['editorial']}) — {precio_txt}")
        lineas.append(f"\n*Total:* {tot:.2f} € (con -5%: *{tot5:.2f} €*)\n")
    else:
        lineas.append("✅ Esta semana no sale nada de tus series.\n")

    if estrenos:
        lineas.append("✨ *Estrenos (#1) de la semana:*")
        for e in estrenos[:12]:
            lineas.append(f"• {e['serie']} #1 ({e['editorial']})")

    requests.post(
        f"https://api.telegram.org/bot{tg_token}/sendMessage",
        json={"chat_id": tg_chat, "text": "\n".join(lineas), "parse_mode": "Markdown"},
        timeout=15
    )

if __name__ == "__main__":
    novedades = descargar_novedades()
    mis_series = leer_google_sheet_series()
    portadas = cargar_portadas_cache()
    portadas = actualizar_portadas(novedades, mis_series, portadas)

    with open(PORTADAS_FILE, "w", encoding="utf-8") as f:
        json.dump(portadas, f, ensure_ascii=False, indent=2)

    with open("novedades.json", "w", encoding="utf-8") as f:
        json.dump(novedades, f, ensure_ascii=False, indent=2)

    print(f"Listo: {len(novedades)} novedades y {len(portadas)} portadas totales.")
    enviar_telegram_si_configurado(novedades, mis_series)
