import urllib.request
import urllib.parse
import re
import json
import hashlib
import unicodedata
import subprocess
import concurrent.futures
import shutil
import glob
import os

DEFAULT_LOGO = "https://i.ibb.co/kszxTgHm/B74-D2-F54-1693-4-DB5-AB5-F-80-AA15987-B7-A.png"
ECUADOR_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/ec.m3u"
RADIOS_EC_URL = "https://raw.githubusercontent.com/dev-x-mj/radioEC-list/refs/heads/main/radios_ecuador.m3u"
IPTV_API_CHANNELS = "https://iptv-org.github.io/api/channels.json"
IPTV_API_LOGOS = "https://iptv-org.github.io/api/logos.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

ARCHIVO_PROPIOS = "mis_canales.m3u"

MIS_CANALES_RESPALDO = """
#EXTINF:-1 tvg-id="DragonBall_24/7_1" tvg-name="DB/Z" tvg-logo="https://www.vertvcable.com/wp-content/uploads/2026/07/dagonballz.jpg" group-title="24/7 y más (Experimental)",Dragon Ball/DBZ 24/7
https://183.bozztv.com/giatv/giatv-dball/dball/playlist.m3u8

#EXTINF:-1 tvg-id="simpsons_1" tvg-name="simpsons" tvg-logo="" group-title="24/7 y más (Experimental)",Los Simpsons 24/7
https://live20.bozztv.com/akamaissh101/ssh101/simplat/playlist.m3u8

#EXTINF:-1 tvg-id="simpsons_2" tvg-name="simpsons" tvg-logo="" group-title="24/7 y más (Experimental)",Los Simpsons 24/7 (Op.2)
https://lbgo.bozztv.com/ssh101/ssh101/simptestnews/playlist.m3u8

#EXTINF:-1 tvg-id="caricaturas_1" tvg-name="caricaturas" tvg-logo="" group-title="24/7 y más (Experimental)",Caricaturas 24/7
https://lbgo.bozztv.com/ssh101/ssh101/tvwxfxxgo/playlist.m3u8

#EXTINF:-1 tvg-id="chavo_1" tvg-name="Chavo8" tvg-logo="" group-title="24/7 y más (Experimental)",Chavo del 8 24/7
https://live20.bozztv.com/giatvplayout7/giatv-211465/playlist.m3u8

#EXTINF:-1 tvg-id="chespirito_1" tvg-name="Chespirito" tvg-logo="https://static.wikia.nocookie.net/logopedia/images/9/93/Chespirito_Cut_1617889980592.png" group-title="24/7 y más (Experimental)",Chespirito 24/7
https://live20.bozztv.com/giatvplayout7/giatv-211111/playlist.m3u8

#EXTINF:-1 tvg-id="Locomotion_1" tvg-name="locomotion" tvg-logo="https://ibb.co/8gBHbjMs" group-title="24/7 y más (Experimental)",Locomotion
http://146.19.49.197:81/live/loco_hi/index.m3u8

#EXTINF:-1 tvg-id="magickids" tvg-name="Magic Kids" tvg-logo="https://upload.wikimedia.org/wikipedia/commons/d/d6/Logomagic96.png" group-title="24/7 y más (Experimental)",Magic Kids
https://kiiroilabs.ddns.net/magickids/stream/stream.m3u8

#EXTINF:-1 tvg-id="Espn_1" tvg-name="ESPN" tvg-logo="http://cdn.iconscout.com/icon/free/png-512/free-espn-logo-icon-svg-download-png-461787.png" group-title="Deportes",ESPN
http://190.61.101.11:7050/play/a09k/index.m3u8?hls

#EXTINF:-1 tvg-id="Espn2" tvg-name="ESPN_2" tvg-logo="https://upload.wikimedia.org/wikipedia/commons/thumb/b/bf/ESPN2_logo.svg/960px-ESPN2_logo.svg.png" group-title="Deportes",ESPN 2
http://190.61.101.11:7050/play/a05c/index.m3u8?hls
"""

def encontrar_ejecutable():
    for herramienta in ["ffprobe", "ffmpeg"]:
        ruta = shutil.which(herramienta)
        if ruta:
            return herramienta, ruta
            
    rutas_posibles = [
        r"C:\ffmpeg\bin\ffprobe.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\**\*ffprobe*.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\**\*ffmpeg*.exe"),
    ]
    for patron in rutas_posibles:
        encontrados = glob.glob(patron, recursive=True)
        if encontrados:
            ejecutable = encontrados[0]
            tipo = "ffprobe" if "ffprobe" in ejecutable.lower() else "ffmpeg"
            return tipo, ejecutable
            
    return None, None

TIPO_HERRAMIENTA, RUTA_FFMPEG = encontrar_ejecutable()

def normalize_text(text):
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', text.lower()).encode('ASCII', 'ignore').decode('utf-8')
    text = re.sub(r'\[.*?\]', '', text)
    text = re.sub(r'\(.*?\)', '', text)
    text = re.sub(r'\b(hd|fhd|sd|uhd|4k|tv|ec|ecuador|24/7|canal)\b', '', text)
    return re.sub(r'[^a-z0-9]', '', text)

def fetch_text(url):
    print(f"Descargando {url}...")
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.read().decode('utf-8', errors='ignore')
    except Exception as e:
        print(f"  -> Error descargando {url}: {e}")
        return ""

def cargar_base_logos():
    print("Cargando logos desde la API oficial de iptv-org...")
    raw_logos = fetch_text(IPTV_API_LOGOS)
    raw_channels = fetch_text(IPTV_API_CHANNELS)
    
    logos_por_id = {}
    logos_por_nombre = {}
    
    if raw_logos:
        try:
            for item in json.loads(raw_logos):
                ch_id = item.get("channel", "").lower()
                logo_url = item.get("url", "")
                if ch_id and logo_url and ch_id not in logos_por_id:
                    logos_por_id[ch_id] = logo_url
        except Exception as e:
            print(f"  -> Error leyendo logos.json: {e}")

    if raw_channels:
        try:
            for ch in json.loads(raw_channels):
                ch_id = ch.get("id", "").lower()
                logo_url = logos_por_id.get(ch_id) or ch.get("logo")
                if not logo_url:
                    continue
                logos_por_id[ch_id] = logo_url
                for nom in [ch.get("name", "")] + ch.get("alt_names", []):
                    norm = normalize_text(nom)
                    if norm and norm not in logos_por_nombre:
                        logos_por_nombre[norm] = logo_url
        except Exception as e:
            print(f"  -> Error leyendo channels.json: {e}")
            
    print(f"  -> {len(logos_por_id)} logos por ID y {len(logos_por_nombre)} por nombre listos.")
    return logos_por_id, logos_por_nombre

def buscar_logo(tvg_id, nombre, logo_actual, logos_id, logos_nombre, es_radio=False):
    if logo_actual and logo_actual.strip().startswith("http") and logo_actual.strip() != DEFAULT_LOGO:
        return logo_actual.strip()
        
    # Si es radio y no trajo logo, no cruzar con canales de TV para evitar logos equivocados
    if es_radio:
        return DEFAULT_LOGO

    if tvg_id:
        id_clean = tvg_id.lower().split('@')[0].strip()
        if id_clean in logos_id:
            return logos_id[id_clean]
            
    norm = normalize_text(nombre)
    if norm in logos_nombre:
        return logos_nombre[norm]
        
    if len(norm) >= 4:
        for key_nombre, url_logo in logos_nombre.items():
            if len(key_nombre) >= 4 and (norm in key_nombre or key_nombre in norm):
                return url_logo
                
    return DEFAULT_LOGO

def parse_m3u(lines, logos_id, logos_nombre, override_group=None, es_radio=False):
    items = []
    current_item = None
    
    for line in lines:
        line = line.strip()
        if not line:
            continue
            
        if line.startswith("#EXTINF:"):
            tvg_id_match = re.search(r'tvg-id="([^"]*)"', line)
            logo_match = re.search(r'tvg-logo="([^"]*)"', line)
            group_match = re.search(r'group-title="([^"]*)"', line)
            
            name = line.split(',')[-1].strip() or "Canal Desconocido"
            tvg_id = tvg_id_match.group(1) if tvg_id_match else ""
            raw_logo = logo_match.group(1) if logo_match else ""
            
            logo = buscar_logo(tvg_id, name, raw_logo, logos_id, logos_nombre, es_radio=es_radio)
            
            if override_group:
                group = override_group
            else:
                base_group = group_match.group(1).strip() if group_match else ("General" if es_radio else "Canales Propios")
                group = f"{base_group} (Radios)" if es_radio else base_group
            
            current_item = {
                "title": name,
                "tvg_id": tvg_id,
                "kind": "live",
                "logo": logo,
                "_groupName": group,
                "headers": {}
            }
            
        elif line.startswith("#EXTVLCOPT:") and current_item:
            if "http-user-agent=" in line.lower():
                current_item["headers"]["User-Agent"] = line.split("=", 1)[1].strip()
            elif "http-referrer=" in line.lower():
                current_item["headers"]["Referer"] = line.split("=", 1)[1].strip()
                
        elif line.startswith("http") and current_item:
            if "|" in line:
                base_url, params = line.split("|", 1)
                for param in params.split("&"):
                    if "=" in param:
                        k, v = param.split("=", 1)
                        current_item["headers"][k] = v
            else:
                base_url = line
                
            if "User-Agent" not in current_item["headers"]:
                current_item["headers"]["User-Agent"] = USER_AGENT
                
            current_item["ref"] = base_url.strip()
            current_item["id"] = ("rad-" if es_radio else "ch-") + hashlib.sha1(base_url.encode('utf-8')).hexdigest()[:16]
            items.append(current_item)
            current_item = None
            
    return items

def verificar_stream_video(canal):
    if not RUTA_FFMPEG:
        return canal

    url = canal["ref"]
    ua = canal["headers"].get("User-Agent", USER_AGENT)
    referer = canal["headers"].get("Referer", "")
    
    headers_str = f"User-Agent: {ua}\r\n"
    if referer:
        headers_str += f"Referer: {referer}\r\n"

    if TIPO_HERRAMIENTA == "ffprobe":
        cmd = [
            RUTA_FFMPEG, "-v", "error", "-headers", headers_str,
            "-select_streams", "v:0", "-show_entries", "stream=codec_type",
            "-of", "csv=p=0", "-rw_timeout", "8000000", url
        ]
    else:
        cmd = [
            RUTA_FFMPEG, "-v", "error", "-headers", headers_str,
            "-rw_timeout", "8000000", "-i", url, "-t", "1", "-f", "null", "-"
        ]
    
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=12)
        valido = ("video" in res.stdout.decode('utf-8', errors='ignore')) if TIPO_HERRAMIENTA == "ffprobe" else (res.returncode == 0)
            
        if valido:
            print(f"  [ACTIVO] {canal['title']}")
            return canal
        else:
            print(f"  [SIN VIDEO] {canal['title']} -> Eliminado")
            return None
    except subprocess.TimeoutExpired:
        print(f"  [TIMEOUT] {canal['title']} -> Eliminado")
        return None
    except Exception:
        print(f"  [ERROR] {canal['title']} -> Eliminado")
        return None

def filtrar_canales_activos(canales, max_workers=12):
    if not RUTA_FFMPEG:
        print("\n[AVISO] No se encontró ffprobe/ffmpeg en el sistema. Se omitirá el filtro de video.")
        return canales
        
    print(f"\nVerificando señal de video con {TIPO_HERRAMIENTA} en {len(canales)} canales de TV...")
    activos = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        for r in executor.map(verificar_stream_video, canales):
            if r is not None:
                activos.append(r)
    return activos

def generar_addon_stremio(catalogo_final, base_dir="addon"):
    if os.path.exists(base_dir):
        shutil.rmtree(base_dir)

    os.makedirs(f"{base_dir}/catalog/tv/ecuador_tv", exist_ok=True)
    os.makedirs(f"{base_dir}/meta/tv", exist_ok=True)
    os.makedirs(f"{base_dir}/stream/tv", exist_ok=True)

    nombres_categorias = [cat["title"] for cat in catalogo_final]
    todas_las_metas = []

    for cat in catalogo_final:
        grupo = cat["title"]
        metas_categoria = []

        for canal in cat["items"]:
            stremio_id = f"ec_{canal['id']}"
            logo = canal["logo"]

            meta_item = {
                "id": stremio_id,
                "type": "tv",
                "name": canal["title"],
                "poster": logo,
                "posterShape": "square",
                "genres": [grupo]
            }
            metas_categoria.append(meta_item)
            todas_las_metas.append(meta_item)

            meta_detalle = {
                "meta": {
                    "id": stremio_id,
                    "type": "tv",
                    "name": canal["title"],
                    "logo": logo,
                    "background": logo,
                    "poster": logo,
                    "posterShape": "square",
                    "genres": [grupo],
                    "description": f"Categoría: {grupo} | Señal verificada diariamente."
                }
            }
            with open(f"{base_dir}/meta/tv/{stremio_id}.json", "w", encoding="utf-8") as f:
                json.dump(meta_detalle, f, ensure_ascii=False)

            stream_obj = {
                "title": f"▶ {canal['title']} ({grupo})",
                "url": canal["ref"]
            }
            if canal.get("headers"):
                stream_obj["behaviorHints"] = {
                    "notWebReady": True,
                    "proxyHeaders": {
                        "request": canal["headers"]
                    }
                }

            with open(f"{base_dir}/stream/tv/{stremio_id}.json", "w", encoding="utf-8") as f:
                json.dump({"streams": [stream_obj]}, f, ensure_ascii=False)

        encoded_genre = urllib.parse.quote(grupo)
        with open(f"{base_dir}/catalog/tv/ecuador_tv/genre={encoded_genre}.json", "w", encoding="utf-8") as f:
            json.dump({"metas": metas_categoria}, f, ensure_ascii=False)

    with open(f"{base_dir}/catalog/tv/ecuador_tv.json", "w", encoding="utf-8") as f:
        json.dump({"metas": todas_las_metas}, f, ensure_ascii=False)

    manifest = {
        "id": "org.ecuador.iptv.clean",
        "version": "1.0.0",
        "name": "Ecuador TV & Radios",
        "description": "Canales de TV verificados con FFmpeg y radios de Ecuador.",
        "logo": DEFAULT_LOGO,
        "resources": ["catalog", "meta", "stream"],
        "types": ["tv"],
        "idPrefixes": ["ec_"],
        "catalogs": [
            {
                "type": "tv",
                "id": "ecuador_tv",
                "name": "TV & Radios EC",
                "extra": [
                    {
                        "name": "genre",
                        "options": nombres_categorias,
                        "isRequired": False
                    }
                ]
            }
        ]
    }
    with open(f"{base_dir}/manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"[OK] Addon de Stremio/Nuvio generado en '{base_dir}/manifest.json' con {len(todas_las_metas)} canales.")

def main():
    logos_id, logos_nombre = cargar_base_logos()
    canales_tv = []
    
    # 1. Canales propios
    if os.path.exists(ARCHIVO_PROPIOS):
        print(f"Leyendo canales propios desde {ARCHIVO_PROPIOS}...")
        with open(ARCHIVO_PROPIOS, "r", encoding="utf-8") as f:
            lineas_propios = f.read().splitlines()
    else:
        print("Leyendo canales propios integrados...")
        lineas_propios = MIS_CANALES_RESPALDO.strip().splitlines()
        
    canales_tv.extend(parse_m3u(lineas_propios, logos_id, logos_nombre))
    
    # 2. Canales de TV Ecuador (iptv-org)
    lineas_ec = fetch_text(ECUADOR_URL).splitlines()
    canales_tv.extend(parse_m3u(lineas_ec, logos_id, logos_nombre, override_group="Ecuador"))
    
    # 3. Filtrar señal de video únicamente en canales de TV
    canales_vivos = filtrar_canales_activos(canales_tv, max_workers=12)
    print(f"\nResultado TV: {len(canales_vivos)} de {len(canales_tv)} canales tienen video activo.")

    # 4. Cargar Radios de Ecuador (con sufijo "(Radios)" en cada provincia)
    lineas_radios = fetch_text(RADIOS_EC_URL).splitlines()
    radios_ec = parse_m3u(lineas_radios, logos_id, logos_nombre, es_radio=True)
    print(f"Radios cargadas: {len(radios_ec)} emisoras integradas.")

    # Unir todo en el orden deseado: Propios -> TV Ecuador -> Radios Ecuador
    todos_los_items = canales_vivos + radios_ec
    
    categorias = {}
    for item in todos_los_items:
        grupo = item.pop("_groupName")
        group_id = re.sub(r'[^a-z0-9]', '-', unicodedata.normalize('NFKD', grupo.lower()).encode('ASCII', 'ignore').decode('utf-8')).strip('-')
        
        if group_id not in categorias:
            categorias[group_id] = {"id": group_id, "title": grupo, "items": []}
        categorias[group_id]["items"].append(item)
        
    catalogo_final = list(categorias.values())
    
    with open("catalogo.json", "w", encoding="utf-8") as f:
        json.dump(catalogo_final, f, ensure_ascii=False, indent=2)
        
    with open("ecuador_completo.m3u", "w", encoding="utf-8") as f:
        f.write('#EXTM3U url-tvg="https://iptv-org.github.io/epg/guides/ec.xml"\n')
        for cat in catalogo_final:
            grupo = cat["title"]
            for canal in cat["items"]:
                tvg_id = canal["tvg_id"] if canal["tvg_id"] else canal["id"]
                ua = canal["headers"].get("User-Agent", USER_AGENT)
                ref = canal["headers"].get("Referer", "")
                
                f.write(f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-logo="{canal["logo"]}" group-title="{grupo}",{canal["title"]}\n')
                f.write(f'#EXTVLCOPT:http-user-agent={ua}\n')
                if ref:
                    f.write(f'#EXTVLCOPT:http-referrer={ref}\n')
                f.write(f'{canal["ref"]}\n')
                
    print("[OK] Archivos 'catalogo.json' y 'ecuador_completo.m3u' generados con TV y Radios.")
    generar_addon_stremio(catalogo_final)

if __name__ == "__main__":
    main()