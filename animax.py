import base64
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import parse_qs, quote, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE_URL = "https://animaxlatino.ai.studio"
ARCHIVO_SALIDA = os.getenv("OUTPUT_M3U", "animax_canales.m3u")
VERIFICAR_STREAMS = os.getenv("VERIFY_STREAMS", "false").lower() == "true"

MAX_WORKERS = 4
TIMEOUT = (6, 12)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": USER_AGENT,
    "Referer": f"{BASE_URL}/",
    "Origin": BASE_URL,
}

CAT_ORDER = [
    "Anime 24/7",
    "Doramas 24/7",
    "Caricaturas & Clásicos",
    "Comedia Animada",
    "Infantil & Juvenil",
]


def crear_sesion() -> requests.Session:
    sesion = requests.Session()
    sesion.headers.update(DEFAULT_HEADERS)
    reintentos = Retry(
        total=3,
        backoff_factor=0.8,
        status_forcelist=[408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 524],
        allowed_methods=["GET", "HEAD"],
        raise_on_status=False,
    )
    adaptador = HTTPAdapter(max_retries=reintentos, pool_connections=10, pool_maxsize=10)
    sesion.mount("https://", adaptador)
    sesion.mount("http://", adaptador)
    return sesion


def abs_url(url: str) -> str:
    if not url:
        return ""
    url = str(url).strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith(("http://", "https://")):
        return url
    return BASE_URL + (url if url.startswith("/") else f"/{url}")


def limpiar_texto_m3u(texto: str) -> str:
    limpio = re.sub(r"[\r\n]+", " ", str(texto or "")).strip()
    return limpio.replace('"', "'")


def extraer_stream_desde_jwt(url: str) -> tuple[str, str]:
    url_completa = abs_url(url)
    if not url_completa:
        return "", f"{BASE_URL}/"

    try:
        parsed = urlparse(url_completa)
        qs = parse_qs(parsed.query)
        token = qs.get("token", [None])[0]
        if not token or "." not in token:
            return url_completa, f"{BASE_URL}/"

        partes = token.split(".")
        if len(partes) < 2:
            return url_completa, f"{BASE_URL}/"

        payload_b64 = partes[1]
        padding = "=" * (-len(payload_b64) % 4)
        raw_bytes = base64.urlsafe_b64decode(payload_b64 + padding)
        payload = json.loads(raw_bytes.decode("utf-8"))

        url_real = payload.get("url")
        referer_real = payload.get("referer") or f"{BASE_URL}/"

        if isinstance(url_real, str) and url_real.startswith(("http://", "https://")):
            return url_real.strip(), str(referer_real).strip()
    except Exception:
        pass

    return url_completa, f"{BASE_URL}/"


def verificar_enlace_activo(sesion: requests.Session, url: str, referer: str) -> bool:
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": referer,
        "Range": "bytes=0-1024",
    }
    try:
        with sesion.get(url, headers=headers, stream=True, timeout=(5, 8)) as r:
            if r.status_code in (200, 206):
                chunk = next(r.iter_content(chunk_size=512), b"")
                return len(chunk) > 0
    except Exception:
        return False
    return False


def resolver_canal(sesion: requests.Session, canal: dict) -> dict | None:
    ch_id = str(canal.get("id") or "").strip()
    if not ch_id:
        return None

    nombre = limpiar_texto_m3u(canal.get("name") or ch_id)[:120]
    categoria = limpiar_texto_m3u(canal.get("category") or "Canales")
    logo = abs_url(canal.get("logo") or "")
    raw_stream = ""

    if canal.get("isAnimaxChannel"):
        try:
            r = sesion.get(
                f"{BASE_URL}/api/animax-tv/now?channel={quote(ch_id)}",
                timeout=TIMEOUT,
            )
            if r.ok:
                data = r.json()
                raw_stream = data.get("streamUrl") or ""
                if not raw_stream and isinstance(data.get("fallbackStreams"), list):
                    for fb in data["fallbackStreams"]:
                        if isinstance(fb, dict) and fb.get("url"):
                            raw_stream = fb["url"]
                            break
        except Exception as e:
            print(f"[!] Error en /now para '{nombre}': {e}")
    else:
        raw_stream = canal.get("proxyUrl") or canal.get("streamUrl") or ""

    if not raw_stream:
        return None

    stream_url, referer = extraer_stream_desde_jwt(raw_stream)
    if not stream_url.startswith(("http://", "https://")):
        return None

    if VERIFICAR_STREAMS and not verificar_enlace_activo(sesion, stream_url, referer):
        print(f"[x] Stream caído o bloqueado: {nombre}")
        return None

    return {
        "id": ch_id,
        "nombre": nombre,
        "categoria": categoria,
        "logo": logo,
        "url": stream_url,
        "referer": referer,
    }


def indice_categoria(cat: str) -> tuple[int, str]:
    try:
        return (CAT_ORDER.index(cat), cat)
    except ValueError:
        return (len(CAT_ORDER), cat)


def generar_m3u(archivo_salida: str = ARCHIVO_SALIDA) -> None:
    sesion = crear_sesion()
    resp = sesion.get(f"{BASE_URL}/api/tv-channels", timeout=TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()

    raw_channels = payload.get("channels") if isinstance(payload, dict) else []
    canales_validos = [
        c for c in (raw_channels or [])
        if isinstance(c, dict) and c.get("id") and c.get("verified") is not False
    ]

    if not canales_validos:
        raise SystemExit("[FATAL] La API devolvió 0 canales válidos.")

    resultados = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futuros = {
            pool.submit(resolver_canal, sesion, c): i
            for i, c in enumerate(canales_validos)
        }
        temp = {}
        for futuro in as_completed(futuros):
            idx = futuros[futuro]
            res = futuro.result()
            if res:
                temp[idx] = res

        for idx in sorted(temp.keys()):
            resultados.append(temp[idx])

    if not resultados:
        raise SystemExit("[FATAL] No se pudo resolver ningún stream funcional.")

    resultados.sort(key=lambda x: indice_categoria(x["categoria"]))
    urls_vistas = set()
    lineas = ["#EXTM3U"]
    guardados = 0

    for item in resultados:
        if item["url"] in urls_vistas:
            continue
        urls_vistas.add(item["url"])

        attrs = [
            f'tvg-id="{limpiar_texto_m3u(item["id"])}"',
            f'tvg-name="{item["nombre"]}"',
        ]
        if item["logo"]:
            attrs.append(f'tvg-logo="{item["logo"]}"')
        attrs.append(f'group-title="{item["categoria"]}"')

        exthttp = json.dumps(
            {"User-Agent": USER_AGENT, "Referer": item["referer"]},
            ensure_ascii=False,
        )

        lineas.append(f'#EXTINF:-1 {" ".join(attrs)},{item["nombre"]}')
        lineas.append(f"#EXTVLCOPT:http-user-agent={USER_AGENT}")
        lineas.append(f"#EXTVLCOPT:http-referrer={item['referer']}")
        lineas.append(f"#EXTHTTP:{exthttp}")
        lineas.append(item["url"])
        guardados += 1

    archivo_tmp = f"{archivo_salida}.tmp"
    with open(archivo_tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lineas) + "\n")
    os.replace(archivo_tmp, archivo_salida)

    print(f"[OK] {guardados} canales guardados en '{archivo_salida}'.")


if __name__ == "__main__":
    generar_m3u()