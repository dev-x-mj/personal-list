import urllib.request
import re
import json
import hashlib
import unicodedata
import subprocess
import concurrent.futures
import os

DEFAULT_LOGO = "https://i.ibb.co/kszxTgHm/B74-D2-F54-1693-4-DB5-AB5-F-80-AA15987-B7-A.png"
ECUADOR_URL = "https://raw.githubusercontent.com/iptv-org/iptv/master/streams/ec.m3u"
IPTV_API_CHANNELS = "https://iptv-org.github.io/api/channels.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

# Archivo externo opcional para tus canales (más cómodo que editar el código)
ARCHIVO_PROPIOS = "mis_canales.m3u"

# Respaldo por si no creas el archivo mis_canales.m3u
MIS_CANALES_RESPALDO = """
#EXTINF:-1 tvg-id="DragonBall_24/7_1" tvg-name="DB/Z" tvg-logo="https://www.vertvcable.com/wp-content/uploads/2026/07/dagonballz.jpg" group-title="24/7 y más (Experimental)",Dragon Ball/DBZ 24/7
https://183.bozztv.com/giatv/giatv-dball/dball/playlist.m3u8

#EXTINF:-1 tvg-id="simpsons_1" tvg-name="simpsons" tvg-logo="" group-title="24/7 y más (Experimental)",Los Simpsons 24/7
https://live20.bozztv.com/akamaissh101/ssh101/simplat/playlist.m3u8

#EXTINF:-1 tvg-id="chavo_1" tvg-name="Chavo8" tvg-logo="" group-title="24/7 y más (Experimental)",Chavo del 8 24/7
https://live20.bozztv.com/giatvplayout7/giatv-211465/playlist.m3u8

#EXTINF:-1 tvg-id="Espn_1" tvg-name="ESPN" tvg-logo="" group-title="Deportes",ESPN
http://190.61.101.11:7050/play/a09k/index.m3u8?hls
"""

def normalize_text(text):
    if not text:
        return ""
    text = unicodedata.normalize('NFKD', text.lower()).encode('ASCII', 'ignore').decode('utf-8')
    # Quitar etiquetas comunes como HD, FHD, SD, (Op.2), 24/7 para mejorar búsqueda de logos
    text = re.sub(r'\b(hd|fhd|sd|uhd|4k|tv|ec|ecuador|24/7)\b', '', text)
    text = re.sub(r'\(.*?\)', '', text)
    return re.sub(r'[^a-z0-9]', '', text)

def fetch_text(url):
    print(f"Descargando {url}...")
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return response.read().decode('utf-8', errors='ignore')
    except Exception as e:
        print(f"  -> Error descargando {url}: {e}")
        return ""

def cargar_base_logos():
    """Descarga la base oficial de canales de iptv-org para asignar logos automáticamente."""
    print("Cargando base de datos de logos de iptv-org...")
    raw = fetch_text(IPTV_API_CHANNELS)
    logos_por_id = {}
    logos_por_nombre = {}
    
    if not raw:
        return logos_por_id, logos_por_nombre
        
    try:
        data = json.loads(raw)
        for ch in data:
            logo = ch.get("logo")
            if not logo:
                continue
            ch_id = ch.get("id", "").lower()
            ch_name = normalize_text(ch.get("name", ""))
            
            if ch_id:
                logos_por_id[ch_id] = logo
            if ch_name and ch_name not in logos_por_nombre:
                logos_por_nombre[ch_name] = logo
                
            for alt in ch.get("alt_names", []):
                alt_norm = normalize_text(alt)
                if alt_norm and alt_norm not in logos_por_nombre:
                    logos_por_nombre[alt_norm] = logo
    except Exception as e:
        print(f"  -> Error procesando JSON de logos: {e}")
        
    print(f"  -> {len(logos_por_id)} logos indexados.")
    return logos_por_id, logos_por_nombre

def buscar_logo(tvg_id, nombre, logo_actual, logos_id, logos_nombre):
    if logo_actual and logo_actual.strip().startswith("http"):
        return logo_actual.strip()
        
    # 1. Buscar por tvg-id exacto (ej. Ecuavisa.ec)
    if tvg_id:
        id_clean = tvg_id.lower().split('@')[0]
        if id_clean in logos_id:
            return logos_id[id_clean]
            
    # 2. Buscar por nombre normalizado
    norm = normalize_text(nombre)
    if norm in logos_nombre:
        return logos_nombre[norm]
        
    return DEFAULT_LOGO

def parse_m3u(lines, logos_id, logos_nombre, override_group=None):
    items = []
    current_item = None
    vlc_opts = []
    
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
            
            logo = buscar_logo(tvg_id, name, raw_logo, logos_id, logos_nombre)
            group = override_group if override_group else (group_match.group(1) if group_match else "Canales Propios")
            
            current_item = {
                "title": name,
                "tvg_id": tvg_id,
                "kind": "live",
                "logo": logo,
                "_groupName": group,
                "headers": {}
            }
            vlc_opts = []
            
        elif line.startswith("#EXTVLCOPT:") and current_item:
            vlc_opts.append(line)
            if "http-user-agent=" in line.lower():
                current_item["headers"]["User-Agent"] = line.split("=", 1)[1].strip()
            elif "http-referrer=" in line.lower():
                current_item["headers"]["Referer"] = line.split("=", 1)[1].strip()
                
        elif line.startswith("http") and current_item:
            # Separar URL si ya trae parámetros estilo Kodi (|User-Agent=...)
            if "|" in line:
                base_url, params = line.split("|", 1)
                for param in params.split("&"):
                    if "=" in param:
                        k, v = param.split("=", 1)
                        current_item["headers"][k] = v
            else:
                base_url = line
                
            # Asegurar User-Agent por defecto si no tiene
            if "User-Agent" not in current_item["headers"]:
                current_item["headers"]["User-Agent"] = USER_AGENT
                
            current_item["ref"] = base_url.strip()
            current_item["id"] = "ch-" + hashlib.sha1(base_url.encode('utf-8')).hexdigest()[:16]
            items.append(current_item)
            current_item = None
            
    return items

def verificar_stream_video(canal):
    """Usa ffprobe para comprobar si el enlace realmente entrega flujo de video."""
    url = canal["ref"]
    ua = canal["headers"].get("User-Agent", USER_AGENT)
    referer = canal["headers"].get("Referer", "")
    
    headers_str = f"User-Agent: {ua}\r\n"
    if referer:
        headers_str += f"Referer: {referer}\r\n"
        
    cmd = [
        "ffprobe",
        "-v", "error",
        "-headers", headers_str,
        "-select_streams", "v:0",
        "-show_entries", "stream=codec_type",
        "-of", "csv=p=0",
        "-rw_timeout", "8000000",  # Timeout de red de 8 segundos (en microsegundos)
        url
    ]
    
    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=12)
        salida = res.stdout.decode('utf-8').strip()
        if "video" in salida:
            print(f"  [ACTIVO] {canal['title']}")
            return canal
        else:
            print(f"  [SIN VIDEO] {canal['title']} -> Eliminado")
            return None
    except subprocess.TimeoutExpired:
        print(f"  [TIMEOUT] {canal['title']} -> Eliminado")
        return None
    except FileNotFoundError:
        print("  [AVISO] ffprobe no está instalado. Saltando verificación de video.")
        return canal
    except Exception:
        print(f"  [ERROR] {canal['title']} -> Eliminado")
        return None

def filtrar_canales_activos(canales, max_workers=10):
    print(f"\nVerificando señal de video en {len(canales)} canales (esto tomará unos segundos)...")
    activos = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        resultados = executor.map(verificar_stream_video, canales)
        for r in resultados:
            if r is not None:
                activos.append(r)
    return activos

def main():
    logos_id, logos_nombre = cargar_base_logos()
    canales_totales = []
    
    # 1. Cargar Canales Propios (desde archivo externo si existe, o desde respaldo)
    if os.path.exists(ARCHIVO_PROPIOS):
        print(f"Leyendo canales propios desde {ARCHIVO_PROPIOS}...")
        with open(ARCHIVO_PROPIOS, "r", encoding="utf-8") as f:
            lineas_propios = f.read().splitlines()
    else:
        print("Leyendo canales propios integrados...")
        lineas_propios = MIS_CANALES_RESPALDO.strip().splitlines()
        
    canales_totales.extend(parse_m3u(lineas_propios, logos_id, logos_nombre))
    
    # 2. Cargar únicamente Ecuador desde iptv-org
    lineas_ec = fetch_text(ECUADOR_URL).splitlines()
    canales_totales.extend(parse_m3u(lineas_ec, logos_id, logos_nombre, override_group="Ecuador"))
    
    # 3. Monitorear y eliminar canales sin video
    canales_vivos = filtrar_canales_activos(canales_totales, max_workers=12)
    print(f"\nResultado: {len(canales_vivos)} de {len(canales_totales)} canales tienen video activo.")
    
    # Agrupar por categorías
    categorias = {}
    for item in canales_vivos:
        grupo = item.pop("_groupName")
        group_id = re.sub(r'[^a-z0-9]', '-', unicodedata.normalize('NFKD', grupo.lower()).encode('ASCII', 'ignore').decode('utf-8'))
        
        if group_id not in categorias:
            categorias[group_id] = {"id": group_id, "title": grupo, "items": []}
        categorias[group_id]["items"].append(item)
        
    catalogo_final = list(categorias.values())
    
    # 4. Guardar JSON (incluye cabeceras)
    with open("catalogo.json", "w", encoding="utf-8") as f:
        json.dump(catalogo_final, f, ensure_ascii=False, indent=2)
        
    # 5. Guardar M3U final con cabeceras compatibles para reproductores
    with open("ecuador_completo.m3u", "w", encoding="utf-8") as f:
        f.write('#EXTM3U url-tvg="https://iptv-org.github.io/epg/guides/ec.xml"\n')
        for cat in catalogo_final:
            grupo = cat["title"]
            for canal in cat["items"]:
                tvg_id = canal["tvg_id"] if canal["tvg_id"] else canal["id"]
                ua = canal["headers"].get("User-Agent", USER_AGENT)
                ref = canal["headers"].get("Referer", "")
                
                f.write(f'#EXTINF:-1 tvg-id="{tvg_id}" tvg-logo="{canal["logo"]}" group-title="{grupo}",{canal["title"]}\n')
                # Cabeceras estándar estilo VLC / Tivimate / OTT Navigator
                f.write(f'#EXTVLCOPT:http-user-agent={ua}\n')
                if ref:
                    f.write(f'#EXTVLCOPT:http-referrer={ref}\n')
                f.write(f'{canal["ref"]}\n')
                
    print("[OK] Archivos 'catalogo.json' y 'ecuador_completo.m3u' generados con éxito.")

if __name__ == "__main__":
    main()