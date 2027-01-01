import csv
import io
import json
import os
import re
import time
import unicodedata
import datetime
from difflib import SequenceMatcher
import requests

ICS_URL = "https://laestanteriaoculta.es/lanzamientos/manga/calendario.ics"
PORTADAS_FILE = "portadas.json"
BOT_HEADERS = {"User-Agent": "MangaTrackBot/1.0 (https://github.com/naikitu/mangatrack)"}

STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al",
    "y", "e", "o", "en", "con", "sin", "por", "para", "a", "que", "es", "no",
    "se", "su", "sus", "mi", "tu", "lo", "le", "me", "te", "como", "mas",
    "the", "and", "of", "in", "to", "for", "with", "on", "at", "by", "from",
    "manga", "vol", "tomo", "edicion", "edition", "integral", "kanzenban", "nueva"
}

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

def palabras_clave(texto: str):
    return list(dict.fromkeys([p for p in normalizar(texto).split() if len(p) >= 2 and p not in STOPWORDS]))

def es_mismo_titulo(buscado: str, candidatos: list) -> bool:
    kw_busc = palabras_clave(buscado)
    busc_norm = normalizar(buscado)
    if not busc_norm:
        return False

    for cand in candidatos:
        if not cand:
            continue
        cand_norm = normalizar(cand)
        if not cand_norm:
            continue
        if busc_norm == cand_norm or busc_norm.replace(" ", "") == cand_norm.replace(" ", ""):
            return True
        if SequenceMatcher(None, busc_norm, cand_norm).ratio() >= 0.75:
            return True
        kw_cand = set(palabras_clave(cand))
        if not kw_busc or not kw_cand:
            continue
        comunes = [w for w in kw_busc if w in kw_cand]
        ratio_busc = len(comunes) / len(kw_busc)
        if len(kw_busc) == 1:
            if len(comunes) == 1 and len(kw_cand) <= 3:
                return True
        elif ratio_busc >= 0.65 and len(comunes) >= 2:
            return True
    return False

def variantes_busqueda(titulo: str):
    variantes = []
    sin_par = re.sub(r"\(.*?\)", "", titulo or "").strip()
    sin_par = re.sub(r"\s+", " ", sin_par)
    if sin_par:
        variantes.append(sin_par)
    if " - " in sin_par:
        for p in reversed([x.strip() for x in sin_par.split(" - ") if len(x.strip()) > 3]):
            if p not in variantes:
                variantes.append(p)
    elif ": " in sin_par:
        antes = sin_par.split(": ", 1)[0].strip()
        if len(antes) > 4 and antes not in variantes:
            variantes.append(antes)
    elif ". " in sin_par:
        antes = sin_par.split(". ", 1)[0].strip()
        if len(antes) > 4 and antes not in variantes:
            variantes.append(antes)
    return variantes or [titulo]

def parsear_titulo_y_tomo(summary: str):
    limpio = summary.strip()
    limpio = re.sub(r"\s*\((sh[ôo]jo|sh[ôo]nen|seinen|josei|kodomo|yuri|bl|manga)\)\s*$", "", limpio, flags=re.IGNORECASE)

    m = re.search(r"^(.*?)[,\s]+(?:n[º°o]\.?|vol\.?|#)\s*0*(\d{1,3})(?:/\d+)?(?:\s+.*)?$", limpio, re.IGNORECASE)
    if m:
        return re.sub(r"[,:\-–—.]+$", "", m.group(1)).strip(), int(m.group(2))

    m2 = re.search(r"^(.*?)[,\s]+0*(\d{1,3})\s*$", limpio)
    if m2:
        return re.sub(r"[,:\-–—.]+$", "", m2.group(1)).strip(), int(m2.group(2))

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
                    # Limpiar una sola vez las portadas antiguas que no pasaron filtro estricto
                    if data.get("_version") != "2":
                        print("Limpiando caché antigua para revalidar portadas con filtro estricto...")
                        return {"_version": "2"}
                    return data
        except Exception:
            pass
    return {"_version": "2"}

def buscar_apple_books_es(titulo_q: str):
    try:
        r = requests.get(
            "https://itunes.apple.com/search",
            params={"term": titulo_q, "country": "es", "media": "ebook", "limit": 5},
            headers=BOT_HEADERS,
            timeout=5,
        )
        if r.status_code == 200:
            for item in r.json().get("results", []):
                nombre = item.get("trackName", "")
                art = item.get("artworkUrl100")
                if art and es_mismo_titulo(titulo_q, [nombre]):
                    return art.replace("100x100bb", "600x600bb")
    except Exception:
        pass
    return None

def buscar_kitsu(titulo_q: str):
    try:
        r = requests.get(
            "https://kitsu.io/api/edge/manga",
            params={"filter[text]": titulo_q, "page[limit]": 4},
            headers={**BOT_HEADERS, "Accept": "application/vnd.api+json"},
            timeout=5,
        )
        if r.status_code == 200:
            for item in r.json().get("data") or []:
                attrs = item.get("attributes") or {}
                candidatos = [attrs.get("canonicalTitle", "")]
                candidatos.extend(list((attrs.get("titles") or {}).values()))
                candidatos.extend(attrs.get("abbreviatedTitles") or [])
                if es_mismo_titulo(titulo_q, candidatos):
                    poster = attrs.get("posterImage") or {}
                    url = poster.get("large") or poster.get("medium") or poster.get("original")
                    if url:
                        return url
    except Exception:
        pass
    return None

def traducir_wikidata_en(titulo_es: str):
    try:
        r = requests.get(
            "https://www.wikidata.org/w/api.php",
            params={"action": "wbsearchentities", "search": titulo_es, "language": "es", "uselang": "en", "limit": 2, "format": "json"},
            headers=BOT_HEADERS,
            timeout=5,
        )
        if r.status_code == 200:
            for res in r.json().get("search") or []:
                desc = (res.get("description") or "").lower()
                if any(k in desc for k in ("manga", "series", "comic", "novel", "anime")):
                    return res.get("label")
    except Exception:
        pass
    return None

def buscar_jikan(titulo_q: str):
    try:
        r = requests.get("https://api.jikan.moe/v4/manga", params={"q": titulo_q, "limit": 3}, headers=BOT_HEADERS, timeout=4)
        if r.status_code == 200:
            for item in r.json().get("data") or []:
                candidatos = [item.get("title", ""), item.get("title_english", ""), item.get("title_japanese", "")]
                candidatos.extend([t.get("title", "") for t in (item.get("titles") or [])])
                if es_mismo_titulo(titulo_q, candidatos):
                    jpg = (item.get("images") or {}).get("jpg") or {}
                    return jpg.get("large_image_url") or jpg.get("image_url"), False
            return None, False
        return None, True
    except Exception:
        return None, True

def buscar_anilist(titulo_q: str):
    query = """
    query ($search: String) {
      Page(page: 1, perPage: 3) {
        media(search: $search, type: MANGA, sort: SEARCH_MATCH) {
          title { romaji english native }
          synonyms
          coverImage { large medium }
        }
      }
    }
    """
    try:
        r = requests.post("https://graphql.anilist.co", json={"query": query, "variables": {"search": titulo_q}}, headers=BOT_HEADERS, timeout=4)
        if r.status_code == 200:
            lista = ((r.json().get("data") or {}).get("Page") or {}).get("media") or []
            for media in lista:
                t = media.get("title") or {}
                candidatos = [t.get("romaji", ""), t.get("english", ""), t.get("native", "")] + (media.get("synonyms") or [])
                if es_mismo_titulo(titulo_q, candidatos):
                    cov = media.get("coverImage") or {}
                    return (cov.get("large") or cov.get("medium")), False
            return None, False
        return None, True
    except Exception:
        return None, True

def descargar_novedades():
    r = requests.get(ICS_URL, headers=BOT_HEADERS, timeout=25)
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

    jikan_fallos, jikan_off = 0, False
    al_fallos, al_off = 0, False
    stats = {"apple": 0, "kitsu": 0, "wikidata": 0, "jikan": 0, "anilist": 0, "sin": []}
    inicio = time.time()

    for clave, titulo in pendientes:
        if portadas_cache.get(clave):
            continue
        if (time.time() - inicio) > 420:
            break

        vars_q = variantes_busqueda(titulo)
        url = None

        for vq in vars_q[:2]:
            url = buscar_apple_books_es(vq)
            if url:
                stats["apple"] += 1
                break

        if not url:
            for vq in vars_q[:2]:
                url = buscar_kitsu(vq)
                if url:
                    stats["kitsu"] += 1
                    break

        if not url:
            titulo_en = traducir_wikidata_en(vars_q[0])
            if titulo_en and normalizar(titulo_en) != normalizar(vars_q[0]):
                url = buscar_kitsu(titulo_en)
                if url:
                    stats["wikidata"] += 1

        if not url and not jikan_off:
            url, err = buscar_jikan(vars_q[-1])
            if err:
                jikan_fallos += 1
                if jikan_fallos >= 3:
                    jikan_off = True
            else:
                jikan_fallos = 0
                if url:
                    stats["jikan"] += 1
            time.sleep(0.5)

        if not url and not al_off:
            url, err = buscar_anilist(vars_q[-1])
            if err:
                al_fallos += 1
                if al_fallos >= 3:
                    al_off = True
            else:
                al_fallos = 0
                if url:
                    stats["anilist"] += 1
            time.sleep(2.1)

        if url:
            portadas_cache[clave] = url
        else:
            stats["sin"].append(titulo)

    print(f"Portadas exactas -> AppleES: {stats['apple']} | Kitsu: {stats['kitsu']} | Wikidata: {stats['wikidata']} | Jikan: {stats['jikan']} | AniList: {stats['anilist']} | Sin portada fiable: {len(stats['sin'])}")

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

    print(f"Listo: {len(novedades)} novedades y {len(portadas) - 1} portadas fiables.")
    enviar_telegram_si_configurado(novedades, mis_series)
