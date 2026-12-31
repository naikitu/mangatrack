import csv
import io
import json
import os
import re
import unicodedata
import datetime
import requests

ICS_URL = "https://laestanteriaoculta.es/lanzamientos/manga/calendario.ics"

EDITORIALES_CONOCIDAS = [
    "Planeta Cómic", "Norma Editorial", "Editorial Ivrea", "Milky Way Ediciones",
    "Panini Manga", "Distrito Manga", "Arechi Manga", "Devir Manga", "Devir",
    "Pika Ediciones", "Ediciones Tomodomo", "Tomodomo", "Fandogamia Editorial",
    "Fandogamia", "Sekai Editorial", "Kitsune Manga", "Ediciones Babylon",
    "Hidra Manga", "Moztros", "Ooso Comics", "Kibook Ediciones", "Reservoir Books",
    "MangaLine Ediciones", "LetraBlanka", "Tsubaki Cómics", "GTM Ediciones",
    "Catway Edicions", "Editorial Yisus"
]

ALIAS_EDITORIALES = {
    "Planeta Cómic": "Planeta Comics",
    "Devir": "Devir Manga",
    "Tomodomo": "Ediciones Tomodomo",
    "Fandogamia": "Fandogamia Editorial",
    "Ivrea": "Editorial Ivrea",
}

def normalizar(texto: str) -> str:
    texto = (texto or "").lower().strip()
    texto = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    texto = re.sub(r"\((devir|norma|planeta|tomos)\)", "", texto)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()

def parsear_titulo_y_tomo(summary: str):
    limpio = summary.strip()
    limpio = re.sub(r"\s*\((sh[ôo]jo|sh[ôo]nen|seinen|josei|kodomo|yuri|bl|manga)\)\s*$", "", limpio, flags=re.IGNORECASE)

    m = re.search(r"^(.*?)\s+(?:n[º°o]\.?|vol\.?|#)\s*0*(\d{1,3})(?:/\d+)?(?:\s+.*)?$", limpio, re.IGNORECASE)
    if m:
        return m.group(1).strip(), int(m.group(2))

    m2 = re.search(r"^(.*?)\s+0*(\d{1,3})\s*$", limpio)
    if m2:
        return m2.group(1).strip(), int(m2.group(2))

    return limpio, 1

def extraer_editorial_y_precio(texto_desc: str, summary: str):
    combinado = f"{summary}\n{texto_desc}"
    pvp = 0.0
    m_precio = re.search(r"(\d+[.,]\d{2})\s*€", combinado)
    if m_precio:
        pvp = round(float(m_precio.group(1).replace(",", ".")), 2)

    editorial = "Otra Editorial"
    combinado_norm = normalizar(combinado)
    for ed in EDITORIALES_CONOCIDAS:
        if normalizar(ed) in combinado_norm:
            editorial = ALIAS_EDITORIALES.get(ed, ed)
            break

    return editorial, pvp

def descargar_novedades():
    r = requests.get(ICS_URL, headers={"User-Agent": "MangaTrackBot/1.0"}, timeout=25)
    r.raise_for_status()
    contenido = re.sub(r"\r?\n[ \t]", "", r.text)
    eventos_raw = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", contenido, re.DOTALL)

    resultados = []
    vistas = set()
    id_counter = 1000

    for ev in eventos_raw:
        m_sum = re.search(r"SUMMARY:(.*)", ev)
        m_dt = re.search(r"DTSTART(?:;[^:]*)?:(\d{8})", ev)
        m_desc = re.search(r"DESCRIPTION:(.*)", ev)
        if not (m_sum and m_dt):
            continue

        summary = m_sum.group(1).replace("\\,", ",").replace("\\;", ";").replace("\\n", "\n").strip()
        desc = m_desc.group(1).replace("\\,", ",").replace("\\;", ";").replace("\\n", "\n").strip() if m_desc else ""
        f = m_dt.group(1)
        fecha_iso = f"{f[:4]}-{f[4:6]}-{f[6:8]}"

        serie, num_tomo = parsear_titulo_y_tomo(summary)
        editorial, pvp = extraer_editorial_y_precio(desc, summary)

        clave_unica = (normalizar(serie), num_tomo, fecha_iso)
        if clave_unica in vistas:
            continue
        vistas.add(clave_unica)

        id_counter += 1
        resultados.append({
            "id": id_counter,
            "serie_id": None,
            "serie": serie,
            "editorial": editorial,
            "tomo": num_tomo,
            "fecha": fecha_iso,
            "pvp": pvp,
            "pvp5": round(pvp * 0.95, 2) if pvp else 0.0,
            "tengo": False,
            "estado": "programado"
        })

    resultados.sort(key=lambda x: (x["fecha"], x["editorial"], x["serie"]))
    return resultados

def enviar_telegram_si_configurado(novedades):
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    gs_url = os.environ.get("GSHEET_URL", "").strip()

    if not (tg_token and tg_chat and gs_url):
        print("Telegram/GoogleSheet Secrets no configurados aún. Se omite envío de mensaje.")
        return

    m_id = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", gs_url)
    if not m_id:
        print("URL de Google Sheet no válida en Secrets.")
        return

    sheet_id = m_id.group(1)
    m_gid = re.search(r"[#&?]gid=(\d+)", gs_url)
    gid_param = f"&gid={m_gid.group(1)}" if m_gid else ""
    csv_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv{gid_param}"

    r = requests.get(csv_url, timeout=20)
    r.raise_for_status()
    r.encoding = "utf-8"

    mis_series = {}
    reader = csv.DictReader(io.StringIO(r.text))
    for row in reader:
        titulo = ""
        pvp_val = 0.0
        for k, v in row.items():
            kn = normalizar(k)
            if kn == "manga":
                titulo = (v or "").strip()
            elif kn == "pvp":
                try:
                    pvp_val = float(str(v or "0").replace(",", ".").strip())
                except ValueError:
                    pvp_val = 0.0
        if titulo:
            mis_series[normalizar(titulo)] = {"titulo": titulo, "pvp": pvp_val}

    hoy = datetime.date.today()
    lunes = hoy - datetime.timedelta(days=hoy.weekday())
    domingo = lunes + datetime.timedelta(days=6)
    lunes_iso, domingo_iso = lunes.isoformat(), domingo.isoformat()

    esta_semana = [n for n in novedades if lunes_iso <= n["fecha"] <= domingo_iso]
    mis_lanzamientos = []
    estrenos = []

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
    print("Resumen semanal enviado por Telegram.")

if __name__ == "__main__":
    novedades = descargar_novedades()
    with open("novedades.json", "w", encoding="utf-8") as f:
        json.dump(novedades, f, ensure_ascii=False, indent=2)
    print(f"Guardadas {len(novedades)} novedades en novedades.json")
    enviar_telegram_si_configurado(novedades)
