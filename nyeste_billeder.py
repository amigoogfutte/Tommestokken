"""
Sagsarkiv - Tommestokken (tidligere "Nyeste billeder") – finder billeder, der er lagt på computeren,
og viser dem som mellemstore miniaturer.
  * "Seneste X"  – de X nyeste billeder
  * "I dag"      – alle billeder lagt på i dag
  * "I går"      – alle billeder lagt på i går
Programmet husker den valgte mappe og antal til næste gang.
Ansigtsgenkendelse: lær programmet en person at kende (højreklik på et billede),
og vælg personen i "Person"-feltet for kun at se billeder med hende/ham.
Alt kører lokalt på computeren – intet sendes ud.
"""
import copy
import datetime
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog, colorchooser

try:
    from PIL import Image, ImageOps, ImageTk, ImageDraw, ImageFont
except ImportError:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror("Mangler pakke",
                         "Pakken 'pillow' mangler.\nStart programmet via start_nyeste.bat, "
                         "så installeres den automatisk.")
    raise SystemExit(1)

try:  # gør det muligt at vise iPhone-billeder (HEIC)
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass

try:  # ansigtsgenkendelse
    import numpy as np
    import cv2
    ANSIGT_MULIGT = True
except Exception:
    ANSIGT_MULIGT = False

VIDEOTYPER = (".mp4", ".mov", ".m4v", ".avi", ".mkv", ".3gp", ".wmv", ".mpg", ".mpeg", ".webm", ".mts")


def er_video(sti):
    return sti.lower().endswith(VIDEOTYPER)


BILLEDTYPER = (
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".gif", ".bmp",
    ".tif", ".tiff", ".webp", ".dng",
)
SPRING_OVER = {
    "appdata", "$recycle.bin", "windows", "program files", "program files (x86)",
    "programdata", "node_modules", ".git", ".cache", "system volume information",
}
MINI = 220            # miniaturens størrelse i pixels
FELT = MINI + 24      # pladsen hver miniature fylder
MAKS_DAG = 1000       # højst så mange billeder vises for "I dag"/"I går"

KONFIG_MAPPE = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "NyesteBilleder")
KONFIG_FIL = os.path.join(KONFIG_MAPPE, "indstillinger.json")
PERSON_FIL = os.path.join(KONFIG_MAPPE, "personer.json")
IKKE_FIL = os.path.join(KONFIG_MAPPE, "personer_ikke.json")   # ansigter man har sagt "ikke X" til
IKKE_FILER_FIL = os.path.join(KONFIG_MAPPE, "personer_ikke_filer.json")  # billeder man har sagt "ikke X" til
ANSIGT_CACHE = os.path.join(KONFIG_MAPPE, "ansigter_cache.json")
DATO_CACHE = os.path.join(KONFIG_MAPPE, "datoer_cache.json")
I_SKYEN = 0x1000 | 0x40000 | 0x400000   # OneDrive-filer der ikke er hentet ned
# Når programmet er pakket som .exe (PyInstaller), ligger filerne i sys._MEIPASS
PROGRAM_MAPPE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))

# ---------- om programmet ----------
PROGRAM_NAVN = "Sagsarkiv - Tommestokken"
VERSION = "5.12.1"
VERSION_DATO = "13-12-2026"
LAVET_AF = "Jesper Fløjborg"
FIRMA = "Tømrermester Mogens Knudsen A/S"
VERSIONER = [
    ("5.12.1", "Opdater henter nu altid den allernyeste version: programmet spørger GitHub om den seneste ændring først, så en gammel kopi i GitHubs cache ikke kan snyde (før kunne den sige 'du har den nyeste' i op til 5 minutter efter en ny version)."),
    ("5.12", "Find sedler der ligner: din originale seddel og den seddel du klikker på, vises nu ved siden af hinanden, så de er lette at sammenligne."),
    ("5.11.1", "Leverandør-listen i Søg i følgesedler viser kun hver leverandør én gang, selv om den er stavet med store og små bogstaver (fx BAUHAUS og Bauhaus)."),
    ("5.11", "Højreklik på en seddel i Søg i følgesedler og vælg 'Find sedler der ligner': programmet sammenligner teksten med alle dine andre sedler, viser de 20 der ligner mest og gætter på leverandøren – godt til sedler hvor man ikke ved hvem de er fra."),
    ("5.10.1", "I fanen 'Sidste nye sedler' kan de 20 sedler nu sorteres efter dato, leverandør, sag osv. uden at man hopper tilbage til 'Alle sedler'. Klik på 'Kom ind' for at sortere efter nyeste igen."),
    ("5.10", "Højreklik på en seddel i Søg i følgesedler (både Alle sedler og Sidste nye sedler) og vælg 'Slet seddel': sedlens sider trækkes ud af PDF-filen. De slettede sider lægges i papirkurven som en lille PDF, så det kan fortrydes."),
    ("5.9", "Ny fane 'Sidste nye sedler' i Søg i følgesedler: viser de 20 sedler, der senest er kommet ind i arkivet. Menuen Følgesedler har også 'Sidste nye sedler…'."),
    ("5.8", "Følgeseddel-registret opdateres nu automatisk i baggrunden, når programmet åbnes, og derefter hvert kvarter. Knappen 'Opdatér register' virker stadig."),
    ("5.7", "Ny knap 'Opdater' i menulinjen: programmet henter selv den nyeste version fra GitHub, viser hvad der er nyt og genstarter. Ved opstart tjekkes der én gang om dagen, om der er en ny version."),
    ("5.6", "Følgesedler med sagsnummer ligger nu direkte i måneden: År › måned › Sag 12345.pdf – ingen ekstra 'Sag 12345'-mappe. Gamle Sag-mapper flyttes automatisk op, og de tomme mapper slettes."),
    ("5.5.2", "Flyttes en følgeseddel eller fil til en anden dato (anden måned/sag), slettes de mapper der bliver tomme – også tomme måneds- og årsmapper ovenover."),
    ("5.5.1", "Med kunde ligger kunden nu først: kunde › sted › årstal › måned (fx Civica › Grævlingeløkken 46C, Odense › 2026 › november)."),
    ("5.5", "Kunde/firma ved flyt/kopiér (fx Civica): billederne lægges i årstal › måned › kunde › sted. Programmet husker hvilken kunde et sted hører til."),
    ("5.4.1", "Stednavne viser nu postbyen (fx 5550 Langeskov) i stedet for kommunen (Kerteminde). Gamle gemte adresser rettes automatisk."),
    ("5.4", "Stedforslag når billeder flyttes/kopieres: stedet fra GPS vises som knap. Er billederne taget flere steder, kan de deles op i en mappe pr. sted."),
    ("5.3", "Rediger filer fundet i arkivet: navn, mappe, dato (evt. flyt til årstal › måned), ret den læste tekst, tegn på billeder, drej/slet sider i PDF'er."),
    ("5.2", "Søg i arkivet: programmet læser teksten på alle billeder og PDF'er i arkivmappen (også scannede), så man kan søge efter navne, adresser, varenumre osv. med filter på år og måned."),
    ("5.1.1", "Rettet: starteksten ('Vælg I dag, I går …') blev skåret af i begge sider."),
    ("5.1", "Runde knapper, felter og billedkort med skygge, friske farver (rød Slet med hvid tekst), lille animation i toppen og hjælpetekster når musen holdes over knapper og billeder."),
    ("5.0", "Nyt, roligere look: grafit og tommestok-gul. Én gul hovedknap, neutrale knapper i grupper, rød kun til Slet, og den valgte periode (I dag/I går/Sidste uge/Seneste) står markeret."),
    ("4.9", "Ny knap 'Sidste uge': viser billeder fra de sidste 7 dage (i dag og 6 dage tilbage)."),
    ("4.8", "Klik på det grønne sted under billedet åbner Google Maps, og klik på den blå mappe åbner mappen med billedet markeret."),
    ("4.7", "Ny knap 'Kopi som JPG': laver en JPG-kopi ved siden af billedet (også iPhone HEIC) med dato og GPS."),
    ("4.6", "De gamle månedsmapper slettes sikkert, når de er tømt – også når Windows/OneDrive har skrivebeskyttet dem."),
    ("4.5", "Månedsmapper ligger nu under årstallet (2026 › oktober). Gamle mapper som '2026 oktober' laves automatisk om."),
    ("4.4", "GPS: stedet billedet er taget vises under billedet (klik = kort), og 'Sted og dato' kan skrives på billedet i Tegn og skriv. Tomme mapper slettes, når alle billeder er flyttet eller slettet."),
    ("4.3", "Rigtig optagelsesdato under billederne (også OneDrive-billeder fra iPhone). Musehjulet ruller kun billedoversigten, når musen står over den."),
    ("4.2", "Vælg undermapper der springes over i søgningen."),
    ("4.1", "Navnevinduet foreslår tidligere brugte navne og eksisterende mapper, filtreret mens man skriver."),
    ("4.0", "Billeder med nyt navn lægges i en undermappe med navnet."),
    ("3.9", "Flyt/kopiér kan give billederne et nyt navn med numre (Navn 1, 2, 3 …), med mappens navn som forslag. Mappen vises under hvert billede."),
    ("3.8", "Dubletter (samme billede to gange) skjules og kan lægges i papirkurven."),
    ("3.7", "Nyt navn: Sagsarkiv - Tommestokken. Nyt tømrer-logo."),
    ("3.6", "Om-fane med version og historik."),
    ("3.5", "Kender flere dato-formater (6-4-26, 6/4 2026, 060426 …) og udfylder manglende datoer."),
    ("3.4", "Sortér ved klik på kolonnerne. 'Sortér løse filer'. Rettet fejl med Juni/juni."),
    ("3.3", "Ret leverandør, dato, sag og sider. Zoom i søgevinduet."),
    ("3.2", "Søg i følgesedler efter år og måned."),
    ("3.1", "Søg i følgesedler – også inde i samlede sags-PDF'er. Bogmærker i PDF'erne."),
    ("3.0", "Kan bygges som .exe-fil. Fejl-log."),
    ("2.9", "Zoom i billedet af følgesedlen."),
    ("2.8", "Én samlet PDF pr. sag pr. måned."),
    ("2.7", "Følgesedler: læser leverandør, dato og sagsnummer og gemmer som PDF."),
    ("2.6", "Bedre ansigtsgenkendelse med Ja/Nej-svar og følsomhed."),
    ("2.5", "Videoer, Shift+klik og sortering efter hvornår billedet er taget."),
    ("2.4", "Videoer vises i oversigten."),
    ("2.3", "Alle funktioner i højreklik-menuen."),
    ("2.2", "Omdøb billeder."),
    ("2.1", "Slet billeder (til papirkurven)."),
    ("2.0", "Nyt design. Flyt tekst og tegninger efter de er lavet."),
    ("1.6", "Tegn og skriv på billeder."),
    ("1.5", "Rettet åbning af billeder i OneDrive."),
    ("1.4", "Ansigtsgenkendelse – søg efter personer."),
    ("1.2", "Månedsmapper ud fra hvornår billedet er taget."),
    ("1.1", "Flyt og kopiér til faste mapper."),
    ("1.0", "Første version: find de nyeste billeder, med installationsprogram."),
]
FEJL_LOG = os.path.join(KONFIG_MAPPE, "fejl.log")
MODEL_FIND = os.path.join(PROGRAM_MAPPE, "modeller", "face_detection_yunet_2023mar.onnx")
MODEL_GENKEND = os.path.join(PROGRAM_MAPPE, "modeller", "face_recognition_sface_2021dec.onnx")
LIGHED = 0.37         # hvor ens to ansigter skal være (0–1); højere = strengere
FOELSOMHED = {"Streng": 0.43, "Normal": 0.36, "Løs": 0.30}
ANSIGT_VERSION = 2    # ændres når ansigtsgenkendelsen forbedres, så gamle resultater laves om


def hent_indstillinger():
    try:
        with open(KONFIG_FIL, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def gem_indstillinger(data):
    try:
        os.makedirs(KONFIG_MAPPE, exist_ok=True)
        with open(KONFIG_FIL, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def tilfoejet_tid(st):
    """Hvornår filen kom på computeren (seneste af oprettet/ændret)."""
    oprettet = getattr(st, "st_birthtime", None) or st.st_ctime
    return max(oprettet, st.st_mtime)


def str_storrelse(b):
    for enhed in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.0f} {enhed}" if enhed == "B" else f"{b:.1f} {enhed}"
        b /= 1024
    return f"{b:.1f} TB"


MAANEDER = ["Januar", "Februar", "Marts", "April", "Maj", "Juni", "Juli",
            "August", "September", "Oktober", "November", "December"]


def _gps_fra_exif(exif):
    """(bredde, længde) i decimalgrader fra EXIF's GPS-felt, eller None."""
    try:
        g = exif.get_ifd(0x8825)
        if not g or 2 not in g or 4 not in g:
            return None

        def grader(v):
            d, m, sek = (float(x) for x in v)
            return d + m / 60 + sek / 3600
        lat, lon = grader(g[2]), grader(g[4])
        if str(g.get(1, "N")).strip("\x00 ").upper().startswith("S"):
            lat = -lat
        if str(g.get(3, "E")).strip("\x00 ").upper().startswith("W"):
            lon = -lon
        if abs(lat) < 1e-6 and abs(lon) < 1e-6 or abs(lat) > 90 or abs(lon) > 180:
            return None
        return (round(lat, 6), round(lon, 6))
    except Exception:
        return None


def exif_info(sti):
    """(optagelsesdato eller None, (bredde, længde) eller None) fra billedets EXIF-data."""
    dato = gps = None
    try:
        with Image.open(sti) as img:
            exif = img.getexif()
            tekst = exif.get_ifd(0x8769).get(0x9003) or exif.get_ifd(0x8769).get(0x9004) or exif.get(0x0132)
            gps = _gps_fra_exif(exif)
        if tekst:
            tekst = str(tekst).strip("\x00 ")
            dato = datetime.datetime.strptime(tekst[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        pass
    return dato, gps


def exif_dato(sti):
    """Datoen billedet er taget ifølge billedets EXIF-data (eller None)."""
    return exif_info(sti)[0]


def video_dato(sti):
    """Optagelsestidspunkt fra en MP4/MOV-videos 'mvhd'-felt (Unix-tid) eller None."""
    import struct
    try:
        with open(sti, "rb") as f:
            f.seek(0, 2)
            slut = f.tell()
            pos = 0
            while pos + 8 <= slut:
                f.seek(pos)
                størrelse, typ = struct.unpack(">I4s", f.read(8))
                hl = 8
                if størrelse == 1:
                    størrelse, hl = struct.unpack(">Q", f.read(8))[0], 16
                elif størrelse == 0:
                    størrelse = slut - pos
                if størrelse < hl:
                    return None
                if typ == b"moov":
                    p, ende = pos + hl, pos + størrelse
                    while p + 8 <= ende:
                        f.seek(p)
                        s2, t2 = struct.unpack(">I4s", f.read(8))
                        if t2 == b"mvhd":
                            version = f.read(4)[0]
                            ct = struct.unpack(">Q" if version == 1 else ">I", f.read(8 if version == 1 else 4))[0]
                            ts = ct - 2082844800          # sekunder siden 1904 -> 1970
                            return ts if 946684800 < ts < time.time() + 2 * 86400 else None
                        if s2 < 8:
                            return None
                        p += s2
                    return None
                pos += størrelse
    except Exception:
        pass
    return None


# Optagelsestidspunkt i filnavnet – virker også for billeder, der kun ligger i OneDrive-skyen
NAVN_DATO = [
    (re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\d{0,3}_iOS", re.I), True),   # OneDrive fra iPhone (UTC)
    (re.compile(r"PXL_(20\d{2})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})", re.I), True),               # Google Pixel (UTC)
    (re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})[_\- ]?(\d{2})(\d{2})(\d{2})\d{0,3}(?!\d)"), False),  # IMG_20261027_150406
    (re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})[ _](\d{2})[.\-](\d{2})[.\-](\d{2})"), False),     # 2026-10-27 15.04.06
    (re.compile(r"(?:IMG|VID)-(20\d{2})(\d{2})(\d{2})-WA\d+", re.I), False),                          # WhatsApp (kun dato)
]


def navn_dato(sti):
    navn = os.path.basename(sti)
    for rx, utc in NAVN_DATO:
        m = rx.search(navn)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        h, mi, sek = g[3:6] if len(g) >= 6 else (12, 0, 0)
        try:
            dt = datetime.datetime(g[0], g[1], g[2], h, mi, sek,
                                   tzinfo=datetime.timezone.utc if utc else None)
            ts = dt.timestamp()
        except (ValueError, OverflowError, OSError):
            continue
        if 946684800 < ts < time.time() + 2 * 86400:
            return ts
    return None


def taget_info(sti, st, rør_skyen=False):
    ts, kilde, _ = taget_info_gps(sti, st, rør_skyen)
    return ts, kilde


def taget_info_gps(sti, st, rør_skyen=False):
    """(Unix-tid, kilde) for hvornår billedet/videoen er taget. kilde = 'exif', 'video', 'navn' eller 'fil'.
    Filer der kun ligger i OneDrive-skyen åbnes ikke (de ville blive hentet ned), medmindre rør_skyen=True –
    så bruges tidspunktet i filnavnet, hvis det findes."""
    i_skyen = getattr(st, "st_file_attributes", 0) & I_SKYEN
    if rør_skyen or not i_skyen:
        if er_video(sti):
            v = video_dato(sti)
            if v:
                return v, "video", None
        else:
            d, gps = exif_info(sti)
            if d:
                try:
                    return d.timestamp(), "exif", gps
                except (OverflowError, OSError, ValueError):
                    pass
            n = navn_dato(sti)
            return (n, "navn", gps) if n else (st.st_mtime, "fil", gps)
    n = navn_dato(sti)
    if n:
        return n, "navn", None
    return st.st_mtime, "fil", None


def taget_tid(sti, st, rør_skyen=False):
    return taget_info(sti, st, rør_skyen)[0]


def taget_dato(sti):
    return datetime.datetime.fromtimestamp(taget_tid(sti, os.stat(sti), rør_skyen=True))


def vis_mappe_navn(sti):
    return os.path.basename(os.path.dirname(sti)) or os.path.dirname(sti)


def rund_hjoerner(img, r, bg=(255, 255, 255)):
    """Giver et billede runde hjørner (på hvid baggrund)."""
    img = img.convert("RGBA")
    S = 3
    maske = Image.new("L", (img.width * S, img.height * S), 0)
    ImageDraw.Draw(maske).rounded_rectangle((0, 0, img.width * S - 1, img.height * S - 1), r * S, fill=255)
    maske = maske.resize(img.size, Image.LANCZOS)
    ud = Image.new("RGB", img.size, bg)
    ud.paste(img, (0, 0), Image.composite(img.getchannel("A"), Image.new("L", img.size, 0), maske))
    return ud


def maanedsmappe(sti):
    """Årstal\\måned, fx 2026\\oktober."""
    d = taget_dato(sti)
    return os.path.join(str(d.year), MAANEDER[d.month - 1].lower())


SKRALD = {"thumbs.db", "desktop.ini", ".ds_store", "ehthumbs.db"}   # filer der ikke tæller som indhold
GAMMEL_MAANED = re.compile(r"^(\d{4})[ _-]+(" + "|".join(m.lower() for m in MAANEDER) + r")$", re.I)


def slet_tom_mappe(mappe):
    """Sletter en mappe der kun indeholder skrald (Thumbs.db, desktop.ini …).
    Fjerner først skrivebeskyttelse, som Windows/OneDrive ofte sætter på desktop.ini og mapper."""
    import stat
    for n in os.listdir(mappe):
        f = os.path.join(mappe, n)
        try:
            os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        os.remove(f)
    try:
        os.chmod(mappe, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
    except OSError:
        pass
    os.rmdir(mappe)


def ryd_tomme_op(mappe, stop):
    """Sletter mappen hvis den er tom (Thumbs.db o.l. tæller ikke) og fortsætter opad
    (fx Sag 12345 -> november -> 2026). Stopper ved stop-mappen, som aldrig slettes.
    Returnerer antal slettede mapper."""
    stop_nc = os.path.normcase(os.path.abspath(stop))
    mappe = os.path.abspath(mappe)
    n = 0
    while True:
        nc = os.path.normcase(mappe)
        if nc == stop_nc or not nc.startswith(stop_nc.rstrip(os.sep) + os.sep):
            break
        try:
            indhold = os.listdir(mappe)
        except OSError:
            break
        if any(x.lower() not in SKRALD for x in indhold):
            break
        try:
            slet_tom_mappe(mappe)
            n += 1
        except OSError as e:
            try:
                log_fejl(f"Slet tom mappe {mappe}: {e}")
            except Exception:
                pass
            break
        mappe = os.path.dirname(mappe)
    return n


def flet_ind(kilde, maal):
    """Flytter alt fra mappen kilde ind i mappen maal (findes et navn i forvejen, får filen (1), (2) …).
    Returnerer (antal flyttet, fejl)."""
    os.makedirs(maal, exist_ok=True)
    n, fejl = 0, []
    for navn in os.listdir(kilde):
        k, m = os.path.join(kilde, navn), os.path.join(maal, navn)
        try:
            if os.path.isdir(k) and os.path.isdir(m):
                n2, f2 = flet_ind(k, m)
                n, fejl = n + n2, fejl + f2
                continue
            if os.path.exists(m):
                if navn.lower() in SKRALD:
                    os.remove(k)
                    continue
                base, ext = os.path.splitext(m)
                i = 1
                while os.path.exists(f"{base} ({i}){ext}"):
                    i += 1
                m = f"{base} ({i}){ext}"
            shutil.move(k, m)
            n += 1
        except OSError as e:
            fejl.append(f"{k}: {e}")
    try:
        rest = [x for x in os.listdir(kilde) if x.lower() not in SKRALD]
        if not rest:
            slet_tom_mappe(kilde)
        else:
            fejl.append(f"{kilde}: mappen kunne ikke slettes – der ligger stadig {len(rest)} ting i den")
    except OSError as e:
        fejl.append(f"{kilde}: mappen kunne ikke slettes ({e})")
    return n, fejl


def omlaeg_maanedsmapper(rod, dybde=3):
    """Gamle månedsmapper ('2026 oktober') laves om til årstal\\måned ('2026\\oktober').
    Leder i rod og op til `dybde` niveauer ned. Returnerer (antal mapper lavet om, fejl)."""
    antal, fejl = 0, []
    try:
        navne = os.listdir(rod)
    except OSError:
        return 0, []
    for navn in navne:
        sti = os.path.join(rod, navn)
        if not os.path.isdir(sti):
            continue
        m = GAMMEL_MAANED.match(navn)
        if m:
            _, f = flet_ind(sti, os.path.join(rod, m.group(1), m.group(2).lower()))
            antal, fejl = antal + 1, fejl + f
        elif dybde > 1 and not re.fullmatch(r"\d{4}", navn):
            a, f = omlaeg_maanedsmapper(sti, dybde - 1)
            antal, fejl = antal + a, fejl + f
    return antal, fejl


def laes_json(sti, standard):
    try:
        with open(sti, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return standard


def skriv_json(sti, data):
    try:
        os.makedirs(os.path.dirname(sti), exist_ok=True)
        tmp = sti + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, sti)
    except Exception:
        pass


class Ansigter:
    """Finder og genkender ansigter med OpenCV (YuNet + SFace). Kører lokalt."""

    def __init__(self):
        self.laas = threading.Lock()
        self.finder = cv2.FaceDetectorYN.create(MODEL_FIND, "", (320, 320), 0.75, 0.3, 5000)
        self.genkender = cv2.FaceRecognizerSF.create(MODEL_GENKEND, "")
        self.cache = laes_json(ANSIGT_CACHE, {})
        self.nye = 0

    @staticmethod
    def indlaes(sti, maks=2560):
        with Image.open(sti) as img:
            img.draft("RGB", (maks * 2, maks * 2))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((maks, maks))
            return img.copy()

    def _find(self, pil):
        arr = np.asarray(pil)[:, :, ::-1].copy()  # RGB -> BGR
        h, w = arr.shape[:2]
        self.finder.setInputSize((w, h))
        _, ansigter = self.finder.detect(arr)
        resultat = []
        if ansigter is not None:
            for a in ansigter:
                if min(a[2], a[3]) < 18:      # endnu mindre ansigter er for upålidelige
                    continue
                justeret = self.genkender.alignCrop(arr, a)
                # fingeraftryk af ansigtet + det spejlvendte ansigt -> mere stabil genkendelse
                v1 = self.genkender.feature(justeret).flatten()
                v2 = self.genkender.feature(cv2.flip(justeret, 1)).flatten()
                v = (v1 / (np.linalg.norm(v1) + 1e-9) + v2 / (np.linalg.norm(v2) + 1e-9)).astype(np.float32)
                v /= (np.linalg.norm(v) + 1e-9)
                resultat.append((a, v))
        return resultat

    def ansigter_i(self, sti):
        """Ansigts-fingeraftryk for et billede (gemmes, så næste søgning går hurtigt)."""
        try:
            m = os.stat(sti).st_mtime
        except OSError:
            return []
        noegle = os.path.normcase(sti)
        c = self.cache.get(noegle)
        if c and c.get("m") == m and c.get("v") == ANSIGT_VERSION:
            return [np.array(v, dtype=np.float32) for v in c["f"]]
        try:
            with self.laas:
                fundne = self._find(self.indlaes(sti))
            vektorer = [v for _, v in fundne]
        except Exception:
            vektorer = []
        self.cache[noegle] = {"m": m, "v": ANSIGT_VERSION, "f": [[round(float(x), 4) for x in v] for v in vektorer]}
        self.nye += 1
        if self.nye >= 100:
            self.gem()
        return vektorer

    def ansigter_med_udsnit(self, sti, stoerrelse=110):
        """Til at vælge et ansigt: [(PIL-udsnit, fingeraftryk), …] – største ansigt først."""
        pil = self.indlaes(sti)
        with self.laas:
            fundne = self._find(pil)
        fundne.sort(key=lambda x: -x[0][2] * x[0][3])
        ud = []
        for a, v in fundne:
            x, y, w, h = [int(t) for t in a[:4]]
            m = int(max(w, h) * 0.35)
            udsnit = pil.crop((max(0, x - m), max(0, y - m), min(pil.width, x + w + m), min(pil.height, y + h + m)))
            udsnit.thumbnail((stoerrelse, stoerrelse))
            ud.append((udsnit, v))
        return ud

    @staticmethod
    def ligner(vektorer, eksempler):
        if not vektorer or not eksempler:
            return 0.0
        A = np.asarray(vektorer, dtype=np.float32)
        B = np.asarray(eksempler, dtype=np.float32)
        return float((A @ B.T).max())

    def gem(self):
        self.nye = 0
        skriv_json(ANSIGT_CACHE, self.cache)


def person_model(personer, ikke, navn, graense, ikke_filer=()):
    """Samler alt der skal bruges for at afgøre om et ansigt er en bestemt person."""
    andre = [v for n, vs in personer.items() if n != navn for v in vs]
    nej = ikke.get(navn) or []
    return {"pos": np.asarray(personer[navn], dtype=np.float32),
            "andre": np.asarray(andre, dtype=np.float32) if andre else None,
            "ikke": np.asarray(nej, dtype=np.float32) if nej else None,
            "graense": graense,
            "ikke_filer": set(ikke_filer)}


def person_score(vektorer, model):
    """Bedste lighed for et ansigt i billedet, der er personen – ellers None.
    Et ansigt tæller kun, hvis det ligner personen mere end alle andre kendte personer
    og mere end de ansigter, man har sagt 'det er ikke' til."""
    if not vektorer:
        return None
    A = np.asarray(vektorer, dtype=np.float32)
    sp = (A @ model["pos"].T).max(axis=1)
    ok = sp >= model["graense"]
    if model["andre"] is not None:
        ok &= sp >= (A @ model["andre"].T).max(axis=1)
    if model["ikke"] is not None:
        ok &= sp + 0.08 > (A @ model["ikke"].T).max(axis=1)
    return float(sp[ok].max()) if ok.any() else None


# ---------- udseende ----------
# Friske farver og runde former. Hver slags handling har sin egen farve; Slet er altid rød.
FARVE = {
    "bg": "#f3f4fa", "panel": "#ffffff", "kant": "#e3e5f0", "kant2": "#d4d7e6",
    "tekst": "#1f2240", "daempet": "#6b6f8a",
    "header": "#1e1b4b", "header2": "#2e2a6e", "header_tekst": "#c7c9f5",
    "accent": "#6366f1", "accent_hover": "#7c7ff5", "accent_tryk": "#4f46e5",
    "valgt": "#6366f1", "hover": "#c7c9f5", "billedbg": "#ffffff",
    "link": "#4f46e5", "sted": "#059669", "gul": "#fbbf24",
}
SKRIFT = "Segoe UI"

# farve, mus-over, trykket, tekst
KNAPFARVER = {
    "indigo": ("#6366f1", "#7c7ff5", "#4f46e5", "white"),
    "orange": ("#f97316", "#fb8a3c", "#ea580c", "white"),
    "groen": ("#10b981", "#2fc795", "#059669", "white"),
    "lilla": ("#a855f7", "#b673f9", "#9333ea", "white"),
    "himmel": ("#0ea5e9", "#2db4ee", "#0284c7", "white"),
    "roed": ("#ef4444", "#f25f5f", "#dc2626", "white"),
    "natblaa": ("#2e2a6e", "#3d3890", "#1e1b4b", "white"),
}


def _rund_pil(b, h, r, fyld, kant=None, kantbredde=1.0, skygge=0, skala=4):
    """Afrundet rektangel som RGBA-billede (tegnet stort og skaleret ned, så kanterne bliver bløde)."""
    from PIL import ImageFilter
    S = skala
    img = Image.new("RGBA", (b * S, h * S), (0, 0, 0, 0))
    m = skygge * S
    if skygge:
        lag = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(lag).rounded_rectangle((m, m + S * skygge * 0.6, b * S - m, h * S - m * 0.4),
                                              r * S, fill=(30, 27, 75, 38))
        img = Image.alpha_composite(img, lag.filter(ImageFilter.GaussianBlur(skygge * S * 0.6)))
    d = ImageDraw.Draw(img)
    kasse = (m, m * 0.5, b * S - 1 - m, h * S - 1 - m * 1.4) if skygge else (0, 0, b * S - 1, h * S - 1)
    if kant:
        d.rounded_rectangle(kasse, r * S, fill=kant)
        k = kantbredde * S
        d.rounded_rectangle((kasse[0] + k, kasse[1] + k, kasse[2] - k, kasse[3] - k), max(1, r * S - k), fill=fyld)
    else:
        d.rounded_rectangle(kasse, r * S, fill=fyld)
    return img.resize((b, h), Image.LANCZOS)


def _foto(rod, pil):
    foto = ImageTk.PhotoImage(pil, master=rod)
    if not hasattr(rod, "_tema_billeder"):
        rod._tema_billeder = []
    rod._tema_billeder.append(foto)      # skal gemmes, ellers forsvinder billedet
    return foto


def _rund_element(stil, rod, navn, tilstande, r=9, stoerrelse=(22, 22), kantbredde=1.0, indre=(3, 2)):
    """Opretter et ttk-billedelement med runde hjørner. tilstande: liste af (tilstand, fyld, kant)."""
    b, h = stoerrelse
    billeder = [(t, _foto(rod, _rund_pil(b, h, r, fyld, kant, kantbredde))) for t, fyld, kant in tilstande]
    normal = billeder[-1][1]
    try:
        stil.element_create(navn, "image", normal, *[(t, f) for t, f in billeder[:-1]],
                            border=r + 1, padding=indre, sticky="nsew")
    except tk.TclError:
        pass        # findes allerede


def _rund_knap(stil, rod, navn, fyld, hover, tryk, tekst="white", kant=None, kant_hover=None,
               fed=True, menu=False, deaktiv=("#eceef6", "#a3a6bf"), str_=10, flade="#ffffff"):
    elem = navn.replace(".", "_") + ".rund"
    _rund_element(stil, rod, elem, [
        ("disabled", deaktiv[0], None),
        ("pressed", tryk, kant),
        ("active", hover, kant_hover or kant),
        ("", fyld, kant),
    ])
    if menu:
        stil.layout(navn, [(elem, {"sticky": "nswe", "children": [
            ("Menubutton.padding", {"sticky": "we", "children": [
                ("Menubutton.indicator", {"side": "right", "sticky": ""}),
                ("Menubutton.label", {"side": "left", "sticky": ""})]})]})])
    else:
        stil.layout(navn, [(elem, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])
    # "background" er farven UDEN FOR de runde hjørner – altså fladen knappen står på (se tilpas_hjoerner)
    stil.configure(navn, foreground=tekst, background=flade, arrowcolor=tekst,
                   font=(SKRIFT, str_, "bold" if fed else "normal"),
                   padding=(13, 7), anchor="center", arrowsize=5, arrowpadding=(6, 0, 0, 0))
    stil.map(navn, foreground=[("disabled", deaktiv[1])], arrowcolor=[("disabled", deaktiv[1])],
             background=[(t, flade) for t in ("disabled", "pressed", "active", "focus")])


def _farvet_knap(stil, navn, farve, hover, tryk, base_font=10, tekst="white", kant=None, fed=True):
    """Bagudkompatibel: laver en rund farvet knap."""
    _rund_knap(stil, stil.master, navn, farve, hover, tryk, tekst=tekst, kant=kant, fed=fed,
               menu=navn.endswith("TMenubutton"), str_=base_font)


def anvend_tema(rod):
    F = FARVE
    stil = ttk.Style(rod)
    try:
        stil.theme_use("clam")
    except tk.TclError:
        pass
    rod.configure(bg=F["bg"])
    rod.option_add("*Toplevel.background", F["bg"])
    rod.option_add("*Listbox.background", "white")
    rod.option_add("*Listbox.foreground", F["tekst"])
    rod.option_add("*Listbox.selectBackground", "#e0e1fd")
    rod.option_add("*Listbox.selectForeground", F["tekst"])
    rod.option_add("*Listbox.relief", "flat")
    rod.option_add("*Listbox.highlightThickness", 1)
    rod.option_add("*Listbox.highlightColor", F["accent"])
    rod.option_add("*Listbox.highlightBackground", F["kant"])
    rod.option_add("*Menu.background", "white")
    rod.option_add("*Menu.activeBackground", "#eef0ff")
    rod.option_add("*Menu.activeForeground", F["tekst"])
    rod.option_add("*Menu.relief", "flat")

    stil.configure(".", background=F["bg"], foreground=F["tekst"], font=(SKRIFT, 10),
                   bordercolor=F["kant"], lightcolor="white", darkcolor=F["kant"],
                   troughcolor=F["bg"], focuscolor=F["accent"], selectbackground="#e0e1fd",
                   selectforeground=F["tekst"], fieldbackground="white", insertcolor=F["tekst"])
    stil.configure("TFrame", background=F["bg"])
    stil.configure("Panel.TFrame", background=F["panel"])
    stil.configure("TLabel", background=F["bg"], foreground=F["tekst"])
    stil.configure("Panel.TLabel", background=F["panel"], foreground=F["tekst"])
    stil.configure("PanelDaempet.TLabel", background=F["panel"], foreground=F["daempet"], font=(SKRIFT, 9))
    stil.configure("Sektion.TLabel", background=F["panel"], foreground="#8b8fb0", font=(SKRIFT, 8, "bold"))
    stil.configure("Status.TLabel", background=F["header"], foreground="#a5a8d6",
                   font=(SKRIFT, 9), padding=(16, 6))
    stil.configure("TSeparator", background=F["kant"])
    stil.configure("Panel.TCheckbutton", background=F["panel"], foreground=F["tekst"])
    stil.map("Panel.TCheckbutton", background=[("active", F["panel"])])
    for k in ("TCheckbutton", "TRadiobutton"):
        stil.configure(k, background=F["bg"], indicatorbackground="white", indicatorforeground="white",
                       indicatormargin=(0, 0, 6, 0))
        stil.map(k, indicatorbackground=[("selected", F["accent"]), ("active", "#eef0ff")],
                 indicatorforeground=[("selected", "white")], background=[("active", F["bg"])])

    # --- knapper (alle runde) ---
    _rund_knap(stil, rod, "TButton", "white", "#f1f2fb", "#e4e6f8", tekst=F["tekst"],
               kant=F["kant2"], kant_hover="#a5a8f7", fed=False)
    _rund_knap(stil, rod, "TMenubutton", "white", "#f1f2fb", "#e4e6f8", tekst=F["tekst"],
               kant=F["kant2"], kant_hover="#a5a8f7", fed=False, menu=True)
    roller = {"indigo": ("Primaer.TButton", "Blaa.TButton", "Indigo.TButton", "SegmentAktiv.TButton"),
              "orange": ("Orange.TMenubutton", "Orange.TButton"),
              "groen": ("Groen.TButton", "Groen.TMenubutton"),
              "lilla": ("Lilla.TButton",),
              "himmel": ("Teal.TButton",),
              "roed": ("Roed.TButton", "Fare.TButton"),
              "natblaa": ("Moerk.TButton",)}
    for farve, navne in roller.items():
        fyld, hover, tryk, tekst = KNAPFARVER[farve]
        for navn in navne:
            _rund_knap(stil, rod, navn, fyld, hover, tryk, tekst=tekst, menu=navn.endswith("TMenubutton"),
                       deaktiv=("#c7c9f5", "#eef0ff") if navn.startswith("SegmentAktiv") else ("#eceef6", "#a3a6bf"))
    _rund_knap(stil, rod, "Segment.TButton", "white", "#f1f2fb", "#e4e6f8", tekst="#3f4368",
               kant=F["kant2"], kant_hover="#a5a8f7", fed=False)
    _rund_knap(stil, rod, "Header.TButton", "#3d3890", "#4a45a8", "#2e2a6e", tekst="white", str_=9,
               flade=F["header"])
    for navn in ("Segment.TButton", "SegmentAktiv.TButton"):
        stil.configure(navn, padding=(15, 6))

    # --- runde indtastningsfelter ---
    _rund_element(stil, rod, "Felt.rund", [("disabled", "#f3f4fa", F["kant"]), ("focus", "white", F["accent"]),
                                           ("hover", "white", "#a5a8f7"), ("", "white", F["kant2"])],
                  r=8, kantbredde=1.4)
    stil.layout("TEntry", [("Felt.rund", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    stil.layout("TCombobox", [("Felt.rund", {"sticky": "nswe", "children": [
        ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
        ("Combobox.padding", {"sticky": "nswe", "children": [("Combobox.textarea", {"sticky": "nswe"})]})]})])
    stil.layout("TSpinbox", [("Felt.rund", {"side": "top", "sticky": "we", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
            ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]}),
        ("Spinbox.padding", {"sticky": "nswe", "children": [("Spinbox.textarea", {"sticky": "nswe"})]})]})])
    for navn in ("TCombobox", "TSpinbox", "TEntry"):
        stil.configure(navn, fieldbackground="white", background="white", foreground=F["tekst"],
                       arrowcolor="#6b6f8a", bordercolor="white", lightcolor="white",
                       darkcolor="white", padding=(8, 5, 6, 5), arrowsize=11)
        stil.map(navn, background=[("active", "white"), ("pressed", "white")],
                 bordercolor=[("active", "white")], arrowcolor=[("active", F["accent"])])
    stil.map("TCombobox", fieldbackground=[("readonly", "white")],
             foreground=[("readonly", F["tekst"])],
             selectbackground=[("readonly", "white")], selectforeground=[("readonly", F["tekst"])])
    rod.option_add("*TCombobox*Listbox.font", (SKRIFT, 10))

    # --- faneblade, tabeller ---
    stil.configure("TNotebook", background=F["panel"], bordercolor=F["kant"], tabmargins=(0, 0, 0, 0))
    stil.configure("TNotebook.Tab", background=F["bg"], foreground=F["daempet"], padding=(14, 6),
                   font=(SKRIFT, 10), bordercolor=F["kant"], lightcolor=F["bg"])
    stil.map("TNotebook.Tab", background=[("selected", F["panel"])], foreground=[("selected", F["accent"])],
             lightcolor=[("selected", F["accent"])], font=[("selected", (SKRIFT, 10, "bold"))])
    stil.configure("Treeview", rowheight=26, font=(SKRIFT, 10), fieldbackground="white", bordercolor=F["kant"])
    stil.configure("Treeview.Heading", background="#f1f2fb", foreground="#3f4368", font=(SKRIFT, 9, "bold"),
                   bordercolor=F["kant"], lightcolor="#f1f2fb", darkcolor=F["kant"], padding=(6, 5))
    stil.map("Treeview", background=[("selected", "#e0e1fd")], foreground=[("selected", F["tekst"])])
    stil.map("Treeview.Heading", background=[("active", "#e4e6f8")])

    # --- smal, rund rullebjælke uden pile ---
    _rund_element(stil, rod, "Greb.rund", [("pressed", "#8b8fd8", None), ("active", "#a5a8e6", None),
                                           ("", "#cfd2ea", None)], r=5, stoerrelse=(10, 24))
    stil.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Greb.rund", {"expand": "1", "sticky": "nswe"})]})])
    stil.configure("Vertical.TScrollbar", troughcolor=F["bg"], bordercolor=F["bg"], background=F["bg"],
                   lightcolor=F["bg"], darkcolor=F["bg"], gripcount=0, width=10)
    stil.configure("Horizontal.TProgressbar", background=F["accent"], troughcolor="#e4e6f8",
                   bordercolor="#e4e6f8", lightcolor=F["accent"], darkcolor=F["accent"])

    # --- værktøjsknapper i Tegn og skriv ---
    _rund_element(stil, rod, "Vaerktoej.rund", [("selected", F["accent"], None), ("active", "#eef0ff", "#a5a8f7"),
                                                ("", "white", F["kant2"])])
    stil.layout("Vaerktoej.Toolbutton", [("Vaerktoej.rund", {"sticky": "nswe", "children": [
        ("Toolbutton.padding", {"sticky": "nswe", "children": [("Toolbutton.label", {"sticky": "nswe"})]})]})])
    stil.configure("Vaerktoej.Toolbutton", foreground=F["tekst"], padding=(12, 6), font=(SKRIFT, 10, "bold"),
                   anchor="center", background="white")
    stil.map("Vaerktoej.Toolbutton", foreground=[("selected", "white")])

    # --- pille til stien i topbjælken ---
    _rund_element(stil, rod, "Pille.rund", [("hover", "#38337f", None), ("", F["header2"], None)], r=12,
                  stoerrelse=(40, 32))
    stil.layout("Pille.TLabel", [("Pille.rund", {"sticky": "nswe", "children": [
        ("Label.padding", {"sticky": "nswe", "children": [("Label.label", {"sticky": "nswe"})]})]})])
    stil.configure("Pille.TLabel", foreground=F["header_tekst"], background=F["header"],
                   font=(SKRIFT, 9), padding=(14, 7))
    _rund_element(stil, rod, "Antal.rund", [("", "#eef0ff", None)], r=10, stoerrelse=(32, 26))
    stil.layout("Antal.TLabel", [("Antal.rund", {"sticky": "nswe", "children": [
        ("Label.padding", {"sticky": "nswe", "children": [("Label.label", {"sticky": "nswe"})]})]})])
    stil.configure("Antal.TLabel", foreground=F["accent_tryk"], background="white",
                   font=(SKRIFT, 9, "bold"), padding=(10, 4))
    return stil


def tommestok_billede(bredde=2600, hoejde=7):
    """Gul streg med mm-streger – som en tommestok."""
    img = Image.new("RGB", (bredde, hoejde), FARVE["gul"])
    d = ImageDraw.Draw(img)
    for x in range(0, bredde, 6):
        lang = x % 60 == 0
        mellem = x % 30 == 0
        d.line((x, 0, x, hoejde if lang else (4 if mellem else 2)), fill="#7c5a07", width=1)
    d.line((0, hoejde - 1, bredde, hoejde - 1), fill="#d99a06")
    return img


def lav_animation(bg, b=330, h=66, n=96, S=3):
    """Lille animation til topbjælken: et billede hopper fra telefonen ned i en årstal/måned-mappe.
    Returnerer en liste af PIL-billeder."""
    import math
    W, H = b * S, h * S

    def rr(d, kasse, r, **kw):
        d.rounded_rectangle([v * S for v in kasse], r * S, **kw)

    # billedet (et lille foto med himmel, bakke og sol)
    def foto_sprite():
        fw, fh = 30, 24
        sp = Image.new("RGBA", (fw * S, fh * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(sp)
        rr(d, (0, 0, fw - 1, fh - 1), 4, fill="white")
        rr(d, (2.2, 2.2, fw - 3.2, fh - 3.2), 3, fill="#7dd3fc")
        d.ellipse([v * S for v in (19, 5, 25, 11)], fill="#fde047")
        d.polygon([(2.4 * S, (fh - 3.4) * S), (11 * S, 11 * S), (17 * S, 16 * S), (21 * S, 13 * S),
                   ((fw - 3.4) * S, (fh - 3.4) * S)], fill="#34d399")
        return sp
    SPRITE = foto_sprite()

    tlf_x, tlf_y = 30, 10                 # telefon øverst til venstre
    mappe_x, mappe_y = b - 78, 18         # mappe til højre
    start = (tlf_x + 13, tlf_y + 22)
    slut = (mappe_x + 30, mappe_y + 2)

    def telefon(d):
        rr(d, (tlf_x, tlf_y, tlf_x + 26, tlf_y + 46), 6, fill="#0f0d2e")
        rr(d, (tlf_x + 2.5, tlf_y + 5, tlf_x + 23.5, tlf_y + 40), 3, fill="#312e81")
        rr(d, (tlf_x + 9, tlf_y + 2, tlf_x + 17, tlf_y + 3.4), 1, fill="#4b4797")
        rr(d, (tlf_x + 9, tlf_y + 42.4, tlf_x + 17, tlf_y + 43.8), 1, fill="#4b4797")

    def mappe_bag(d):
        rr(d, (mappe_x, mappe_y, mappe_x + 24, mappe_y + 12), 4, fill="#d97706")
        rr(d, (mappe_x, mappe_y + 5, mappe_x + 60, mappe_y + 44), 6, fill="#f59e0b")

    def mappe_for(d, klem=0.0):
        top = mappe_y + 15 + klem * 4
        rr(d, (mappe_x - klem * 2, top, mappe_x + 60 + klem * 2, mappe_y + 44), 6, fill="#fbbf24")
        # lille "2026"-etiket som streger
        rr(d, (mappe_x + 8, top + 8, mappe_x + 30, top + 12), 2, fill="#fde68a")
        rr(d, (mappe_x + 8, top + 15, mappe_x + 22, top + 18), 1.5, fill="#fde68a")

    def bane(u):
        x = start[0] + (slut[0] - start[0]) * u
        y = start[1] + (slut[1] - start[1]) * u - math.sin(math.pi * u) * 26
        return x, y

    rammer = []
    for i in range(n):
        t = i / (n - 1)
        img = Image.new("RGBA", (W, H), bg)
        d = ImageDraw.Draw(img)
        # stiplet bane
        for k in range(1, 22):
            u = k / 22
            x, y = bane(u)
            synlig = 0.18 <= t
            a = 55 if synlig and u <= min(1, (t - 0.18) / 0.47) else 22
            d.ellipse([(x - 1.1) * S, (y - 1.1) * S, (x + 1.1) * S, (y + 1.1) * S], fill=(199, 201, 245, a))
        telefon(d)
        mappe_bag(d)
        # fotoets placering
        vis, skala, vinkel, x, y = True, 1.0, 0.0, *start
        if t < 0.18:                         # dukker op på telefonens skærm
            u = t / 0.18
            skala = 0.35 + 0.65 * (1 - (1 - u) ** 3)
            x, y = start
        elif t < 0.65:                       # flyver i en bue
            u = (t - 0.18) / 0.47
            u = u * u * (3 - 2 * u)
            x, y = bane(u)
            vinkel = math.sin(u * math.pi) * -18
            skala = 1 - 0.15 * u
        elif t < 0.74:                       # falder ned i mappen
            u = (t - 0.65) / 0.09
            x, y = slut[0], slut[1] + (u * u) * 20
            skala = 0.85
        else:
            vis = False
        klem = 0.0
        if 0.72 <= t < 0.86:
            klem = math.sin((t - 0.72) / 0.14 * math.pi)
        if vis:
            sp = SPRITE.resize((max(1, int(SPRITE.width * skala)), max(1, int(SPRITE.height * skala))),
                               Image.LANCZOS)
            if vinkel:
                sp = sp.rotate(vinkel, resample=Image.BICUBIC, expand=True)
            img.alpha_composite(sp, (int(x * S - sp.width / 2), int(y * S - sp.height / 2)))
        mappe_for(d if not vis else ImageDraw.Draw(img), klem)
        # grønt flueben når billedet er landet
        if 0.76 <= t < 0.98:
            u = (t - 0.76) / 0.22
            pop = min(1.0, u * 4) * (1 - max(0.0, (u - 0.75) / 0.25))
            r = 7 * (0.6 + 0.4 * min(1.0, u * 4))
            cx, cy = mappe_x + 58, mappe_y + 6 - u * 6
            lag = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dl = ImageDraw.Draw(lag)
            dl.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S],
                       fill=(16, 185, 129, int(255 * pop)))
            dl.line([((cx - r * 0.45) * S, cy * S), ((cx - r * 0.1) * S, (cy + r * 0.38) * S),
                     ((cx + r * 0.5) * S, (cy - r * 0.35) * S)], fill=(255, 255, 255, int(255 * pop)),
                    width=int(1.8 * S), joint="curve")
            img = Image.alpha_composite(img, lag)
        rammer.append(img.convert("RGB").resize((b, h), Image.LANCZOS))
    return rammer


# ---------- hjælpetekster (vises når musen holdes over noget) ----------
TIPS = {
    "I dag": "Vis billeder og videoer, der er taget i dag",
    "I går": "Vis billeder og videoer fra i går",
    "Sidste uge": "Vis billeder og videoer fra de sidste 7 dage",
    "Vis": "Vis det antal nyeste billeder, der står i feltet til venstre",
    "Med videoer": "Tag også videoer med, når der søges",
    "Stop": "Stop søgningen",
    "Skift mappe…": "Vælg hvilken mappe (med undermapper) der skal søges i",
    "Åbn": "Åbn det valgte billede i Windows' billedfremviser\n(dobbeltklik på billedet gør det samme)",
    "Vis i mappe": "Åbn mappen i Stifinder med billedet markeret",
    "Vælg alle": "Vælg alle de viste billeder  (Ctrl+A)",
    "Omdøb": "Giv de valgte billeder et nyt navn – flere får numre 1, 2, 3 …  (F2)",
    "Kopi som JPG": "Lav en JPG-kopi ved siden af billedet\n(fx iPhone-billeder). Originalen røres ikke.",
    "Tegn og skriv": "Tegn pile, ringe og tekst på billedet – eller skriv sted og dato på",
    "Følgeseddel": "Læs de valgte billeder som følgesedler og gem dem\nsom PDF under den rigtige sag og måned",
    "Søg sedler": "Søg i alle gemte følgesedler efter leverandør, sag, dato eller tekst",
    "Søg i arkiv": "Søg i teksten på alle billeder og PDF'er i dit arkiv\n(programmet læser hvad der står på dem)",
    "Skift arkiv…": "Vælg en anden mappe som arkiv",
    "Rediger…": "Ret navn, mappe, dato og den læste tekst for den valgte fil\n"
                "– og tegn på billeder eller drej/slet sider i PDF'er  (F2)",
    "Læs teksten igen": "Læs teksten på filen forfra",
    "Drej siden": "Drej siden en kvart omgang med uret (gemmes i PDF'en)",
    "Slet siden": "Fjern siden fra PDF'en",
    "Tegn og skriv på billedet…": "Åbn billedet i Tegn og skriv",
    "✥  Flyt": "Flyt, gør større/mindre eller slet det, du har tegnet",
    "✏  Pen": "Tegn frit med musen",
    "➜  Pil": "Træk en pil",
    "▭  Firkant": "Træk en firkant",
    "◯  Cirkel": "Træk en ring eller cirkel",
    "Slet": "Flyt de valgte billeder til papirkurven  (Delete)",
    "Flyt til mappe": "Flyt de valgte billeder til en af dine mapper\n– de lægges i årstal › måned",
    "Kopiér til mappe": "Kopiér de valgte billeder til en af dine mapper\n– originalerne bliver liggende",
    "Flyt": "Flyt, gør større/mindre eller slet det, du har tegnet",
    "Pen": "Tegn frit med musen",
    "T  Tekst": "Klik på billedet og skriv en tekst",
    "Pil": "Træk en pil",
    "Firkant": "Træk en firkant",
    "Cirkel": "Træk en ring eller cirkel",
    "Anden farve…": "Vælg en hvilken som helst farve",
    "Fortryd": "Fortryd det sidste  (Ctrl+Z)",
    "Slet valgte": "Slet det markerede element",
    "Ryd alt": "Fjern alt det, du har tegnet og skrevet",
    "Skriv sted og dato på billedet": "Skriv adressen (fra GPS) og datoen, billedet er taget,\nnederst på billedet. Kan flyttes bagefter.",
    "Gem over originalen…": "Gem tegningen direkte i det oprindelige billede",
    "Gem som kopi": "Gem som et nyt billede ved siden af originalen",
    "Gem og næste  ▸": "Gem følgesedlen som PDF og gå videre til den næste",
    "Åbn PDF": "Åbn den valgte følgeseddel",
    "✎  Ret seddel…": "Ret leverandør, dato, sag eller sider for den valgte følgeseddel",
}


class Hjaelpetekster:
    """Viser en lille forklaring, når musen holdes over en knap, et billede osv.
    Teksten findes i widget._tip (tekst eller funktion), ellers ud fra knappens tekst i TIPS."""

    def __init__(self, rod):
        self.rod, self.vindue, self.ventende, self.aktiv = rod, None, None, None
        for klasse in ("TButton", "TMenubutton", "TCheckbutton", "TRadiobutton", "TCombobox", "TSpinbox",
                       "TLabel", "Label", "Toolbutton"):
            rod.bind_class(klasse, "<Enter>", self.ind, add="+")
            rod.bind_class(klasse, "<Leave>", self.ud, add="+")
            rod.bind_class(klasse, "<ButtonPress>", self.ud, add="+")

    @staticmethod
    def tekst_for(w):
        t = getattr(w, "_tip", None)
        if callable(t):
            try:
                t = t()
            except Exception:
                t = None
        if t is None:
            try:
                t = TIPS.get(str(w.cget("text")).strip())
            except (tk.TclError, AttributeError):
                t = None
        return t

    def ind(self, e):
        w = e.widget
        if isinstance(w, str):
            return
        self.ud()
        if not self.tekst_for(w):
            return
        self.aktiv = w
        self.ventende = self.rod.after(550, lambda: self.vis(w))

    def ud(self, e=None):
        if self.ventende:
            try:
                self.rod.after_cancel(self.ventende)
            except tk.TclError:
                pass
            self.ventende = None
        if self.vindue is not None:
            try:
                self.vindue.destroy()
            except tk.TclError:
                pass
            self.vindue = None

    def vis(self, w):
        self.ventende = None
        try:
            if not w.winfo_exists() or w is not self.aktiv:
                return
            tekst = self.tekst_for(w)
            if not tekst:
                return
            px, py = w.winfo_pointerxy()
            v = tk.Toplevel(w)
            v.wm_overrideredirect(True)
            try:
                v.attributes("-topmost", True)
            except tk.TclError:
                pass
            ramme = tk.Frame(v, bg="#4b4797", padx=1, pady=1)
            ramme.pack()
            tk.Label(ramme, text=tekst, bg=FARVE["header"], fg="white", font=(SKRIFT, 9), justify="left",
                     padx=10, pady=6).pack()
            v.update_idletasks()
            sx, sy = w.winfo_screenwidth(), w.winfo_screenheight()
            x = min(px + 14, sx - v.winfo_reqwidth() - 8)
            y = py + 22
            if y + v.winfo_reqheight() > sy - 40:
                y = py - v.winfo_reqheight() - 12
            v.geometry(f"+{x}+{y}")
            self.vindue = v
        except tk.TclError:
            pass


_FLADE_STILE = set()


def tilpas_hjoerner(top):
    """Runde knapper skal kende farven på fladen, de står på, ellers ses firkantede hjørner.
    Går alle knapper i vinduet igennem og giver dem en afledt stil med den rigtige baggrund."""
    stil = ttk.Style(top)

    def flade(w):
        p = w.master
        while p is not None:
            try:
                if isinstance(p, ttk.Widget):
                    bg = stil.lookup(str(p.cget("style")) or p.winfo_class(), "background")
                else:
                    bg = p.cget("bg")
                if bg:
                    return str(bg)
            except (tk.TclError, AttributeError):
                pass
            p = getattr(p, "master", None)
        return FARVE["bg"]

    def gaa(w):
        for c in w.winfo_children():
            try:
                rund = isinstance(c, (ttk.Button, ttk.Menubutton)) or (
                    isinstance(c, (ttk.Radiobutton, ttk.Checkbutton)) and "Toolbutton" in str(c.cget("style"))) or (
                    isinstance(c, ttk.Label) and str(c.cget("style")).endswith(("Pille.TLabel", "Antal.TLabel")))
                if rund:
                    st = str(c.cget("style")) or c.winfo_class()
                    if st.startswith("F_"):
                        st = st.split(".", 1)[1]
                    bg = flade(c)
                    if str(stil.lookup(st, "background")).lower() != bg.lower():
                        ny = "F_" + bg.lstrip("#").lower() + "." + st
                        if ny not in _FLADE_STILE:
                            stil.configure(ny, background=bg)
                            stil.map(ny, background=[(t, bg) for t in ("disabled", "pressed", "active", "focus",
                                                                        "selected", "hover")])
                            _FLADE_STILE.add(ny)
                        if str(c.cget("style")) != ny:
                            c.configure(style=ny)
            except tk.TclError:
                pass
            gaa(c)
    try:
        gaa(top)
    except tk.TclError:
        pass


def saet_tip(widget, tekst):
    widget._tip = tekst
    return widget


# ---------- tegning og tekst på billeder ----------
FARVER = ["#e53935", "#fb8c00", "#fdd835", "#43a047", "#1e88e5", "#8e24aa", "#000000", "#ffffff"]
KAN_OVERSKRIVES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def find_skrift(stoerrelse):
    stoerrelse = max(6, int(round(stoerrelse)))
    for navn in ("arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(navn, stoerrelse)
        except Exception:
            pass
    try:
        return ImageFont.load_default(stoerrelse)
    except Exception:
        return ImageFont.load_default()


def pil_hoved(x1, y1, x2, y2, b):
    """Punkter til en pilespids: (linjens nye slutpunkt, trekant)."""
    import math
    laengde = max(1e-6, math.hypot(x2 - x1, y2 - y1))
    ux, uy = (x2 - x1) / laengde, (y2 - y1) / laengde
    L = min(laengde, b * 4 + 8)
    W = b * 2 + 5
    bx, by = x2 - ux * L, y2 - uy * L
    trekant = [(x2, y2), (bx - uy * W, by + ux * W), (bx + uy * W, by - ux * W)]
    return (bx, by), trekant


def boks(p1, p2):
    (x1, y1), (x2, y2) = p1, p2
    return [min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)]


def tegn_paa_billede(img, handlinger):
    """Tegner alle handlinger på billedet i fuld opløsning."""
    img = img.copy()
    d = ImageDraw.Draw(img)
    for h in handlinger:
        f = h["farve"]
        if h["type"] == "tekst":
            ekstra = {}
            if h.get("kontur"):
                ekstra = {"stroke_width": max(2, int(h["stoerrelse"] / 12)), "stroke_fill": h["kontur"]}
            d.text((h["x"], h["y"]), h["tekst"], fill=f, font=find_skrift(h["stoerrelse"]), **ekstra)
            continue
        b = max(1, int(round(h["bredde"])))
        pts = [tuple(p) for p in h["punkter"]]
        if h["type"] == "pen":
            if len(pts) > 1:
                d.line(pts, fill=f, width=b, joint="curve")
            r = b / 2
            for x, y in pts:  # runde ender og samlinger
                d.ellipse([x - r, y - r, x + r, y + r], fill=f)
        elif len(pts) >= 2:
            if h["type"] == "pil":
                slut, trekant = pil_hoved(*pts[0], *pts[-1], b)
                d.line([pts[0], slut], fill=f, width=b)
                d.polygon(trekant, fill=f)
            elif h["type"] == "firkant":
                d.rectangle(boks(pts[0], pts[-1]), outline=f, width=b)
            elif h["type"] == "cirkel":
                d.ellipse(boks(pts[0], pts[-1]), outline=f, width=b)
    return img


class Tegner(tk.Toplevel):
    """Vindue hvor man kan tegne og skrive på et billede – og flytte det bagefter."""

    VAERKTOEJ = (("flyt", "✥  Flyt"), ("pen", "✏  Pen"), ("tekst", "T  Tekst"),
                 ("pil", "➜  Pil"), ("firkant", "▭  Firkant"), ("cirkel", "◯  Cirkel"))
    HJAELP = {
        "flyt": "Klik på en tekst eller tegning og træk den hen hvor den skal være.  "
                "Dobbeltklik på en tekst for at rette den.  Delete = slet.",
        "pen": "Tegn frit med musen.",
        "tekst": "Klik hvor teksten skal stå.  Klik på en eksisterende tekst for at rette den.",
        "pil": "Træk fra start til spids.",
        "firkant": "Træk fra det ene hjørne til det andet.",
        "cirkel": "Træk for at lave en cirkel eller oval.",
    }

    def __init__(self, app, sti):
        super().__init__(app)
        self.app, self.sti = app, sti
        F = FARVE
        self.configure(bg=F["bg"])
        self.title(f"Tegn og skriv – {os.path.basename(sti)}")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1250, sw - 60)}x{min(880, sh - 90)}")
        self.minsize(820, 520)
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass

        with Image.open(sti) as img:
            self.exif = None
            try:
                ex = img.getexif()
                if len(ex):
                    ex[0x0112] = 1  # billedet bliver drejet rigtigt, så nulstil orientering
                    self.exif = ex.tobytes()
            except Exception:
                pass
            self.original = ImageOps.exif_transpose(img).convert("RGB")
        self.forhaand = self.original.copy()
        self.forhaand.thumbnail((2000, 2000))

        self.handlinger = []
        self.historik = []
        self.valgt = None
        self.aktuel = None
        self.flytter = None
        self.aendret = False
        self.skala, self.fx, self.fy = 1.0, 0, 0
        self.foto = None
        self.farve = FARVER[0]

        # --- værktøjslinje ---
        bar = ttk.Frame(self, style="Panel.TFrame", padding=(14, 10))
        bar.pack(fill="x")
        self.vaerktoej = tk.StringVar(value="pen")
        for navn, tekst in self.VAERKTOEJ:
            ttk.Radiobutton(bar, text=tekst, value=navn, variable=self.vaerktoej,
                            style="Vaerktoej.Toolbutton", command=self.skift_vaerktoej
                            ).pack(side="left", padx=2)

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=14)
        self.palet = tk.Canvas(bar, bg=F["panel"], height=32, width=len(FARVER) * 32 + 4,
                               highlightthickness=0, cursor="hand2")
        self.palet.pack(side="left")
        for i, f in enumerate(FARVER):
            x = i * 32 + 18
            self.palet.create_oval(x - 11, 5, x + 11, 27, fill=f, outline="#cbd5e1", tags=(f"f{i}",))
            self.palet.tag_bind(f"f{i}", "<Button-1>", lambda e, f=f: self.vaelg_farve(f))
        ttk.Button(bar, text="Anden farve…", command=self.anden_farve).pack(side="left", padx=(8, 0))

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=14)
        ttk.Label(bar, text="Streg", style="Panel.TLabel").pack(side="left")
        self.tykkelse = tk.IntVar(value=6)
        sp1 = ttk.Spinbox(bar, from_=1, to=60, textvariable=self.tykkelse, width=4,
                          command=self.anvend_stoerrelse)
        sp1.pack(side="left", padx=(6, 14))
        ttk.Label(bar, text="Tekst", style="Panel.TLabel").pack(side="left")
        self.skrift = tk.IntVar(value=36)
        sp2 = ttk.Spinbox(bar, from_=8, to=300, textvariable=self.skrift, width=4,
                          command=self.anvend_stoerrelse)
        sp2.pack(side="left", padx=6)
        for sp in (sp1, sp2):
            sp.bind("<Return>", lambda e: self.anvend_stoerrelse())

        tk.Frame(self, bg=F["kant"], height=1).pack(fill="x")
        hjaelp = tk.Frame(self, bg="#f8fafc")
        hjaelp.pack(fill="x")
        self.info = tk.Label(hjaelp, text="", bg="#f8fafc", fg=F["daempet"], font=(SKRIFT, 9),
                             anchor="w", padx=16, pady=5)
        self.info.pack(fill="x")

        # --- bund ---
        bund = ttk.Frame(self, style="Panel.TFrame", padding=(14, 10))
        bund.pack(side="bottom", fill="x")
        tk.Frame(self, bg=F["kant"], height=1).pack(side="bottom", fill="x")
        ttk.Button(bund, text="↶  Fortryd", command=self.fortryd).pack(side="left")
        ttk.Button(bund, text="Slet valgte", command=self.slet_valgt).pack(side="left", padx=6)
        ttk.Button(bund, text="Ryd alt", command=self.ryd_alt).pack(side="left")
        ttk.Button(bund, text="Skriv sted og dato på billedet", style="Groen.TButton",
                   command=self.indsaet_sted).pack(side="left", padx=(18, 0))
        ttk.Button(bund, text="Gem som kopi", style="Blaa.TButton",
                   command=lambda: self.gem(over=False)).pack(side="right")
        ttk.Button(bund, text="Gem over originalen…",
                   command=lambda: self.gem(over=True)).pack(side="right", padx=6)
        ttk.Button(bund, text="Luk", command=self.luk).pack(side="right")

        # --- tegneflade ---
        self.c = tk.Canvas(self, bg="#17153d", highlightthickness=0, cursor="crosshair")
        self.c.pack(fill="both", expand=True)

        self.c.bind("<Configure>", lambda e: self.tegn_alt())
        self.c.bind("<ButtonPress-1>", self.tryk)
        self.c.bind("<B1-Motion>", self.traek)
        self.c.bind("<ButtonRelease-1>", self.slip)
        self.c.bind("<Double-Button-1>", self.dobbeltklik)
        self.bind("<Control-z>", lambda e: self.fortryd())
        self.bind("<Delete>", lambda e: self.slet_valgt())
        self.bind("<Escape>", lambda e: self.vaelg(None))
        self.protocol("WM_DELETE_WINDOW", self.luk)
        self.vaelg_farve(self.farve, anvend=False)
        self.skift_vaerktoej()
        self.focus_set()

    # --- hjælpere ---
    def husk(self):
        self.historik.append(copy.deepcopy(self.handlinger))
        del self.historik[:-100]
        self.aendret = True

    def til_billede(self, x, y):
        return ((x - self.fx) / self.skala, (y - self.fy) / self.skala)

    def til_skaerm(self, x, y):
        return (x * self.skala + self.fx, y * self.skala + self.fy)

    def tal(self, var, standard):
        try:
            return max(1, int(var.get()))
        except (tk.TclError, ValueError):
            return standard

    def skift_vaerktoej(self):
        v = self.vaerktoej.get()
        self.c.config(cursor={"flyt": "fleur", "tekst": "xterm"}.get(v, "crosshair"))
        if v != "flyt":
            self.vaelg(None)
        self.info.config(text=self.HJAELP[v] + "   Ctrl+Z = fortryd")

    # --- farver og størrelse ---
    def vaelg_farve(self, f, anvend=True):
        self.farve = f
        self.palet.delete("ring")
        if f in FARVER:
            x = FARVER.index(f) * 32 + 18
            self.palet.create_oval(x - 14, 2, x + 14, 30, outline=FARVE["tekst"], width=2, tags="ring")
        if anvend and self.valgt is not None:
            self.husk()
            self.handlinger[self.valgt]["farve"] = f
            self.tegn_alt()

    def anden_farve(self):
        valg = colorchooser.askcolor(color=self.farve, parent=self, title="Vælg farve")
        if valg and valg[1]:
            self.vaelg_farve(valg[1])

    # --- sted og dato ---
    def indsaet_sted(self):
        try:
            ts, kilde, gps = taget_info_gps(self.sti, os.stat(self.sti), rør_skyen=True)
        except OSError:
            ts, kilde, gps = time.time(), "fil", None
        dato = time.strftime("%d-%m-%Y  kl. %H:%M", time.localtime(ts))
        if not gps:
            if not messagebox.askyesno("Ingen GPS", "Billedet har ingen GPS-koordinater (stedtjenester var slået fra, "
                                       "eller billedet er sendt/redigeret).\n\nVil du indsætte datoen alene?",
                                       parent=self):
                return
            self._saet_sted_tekst(("Taget " if kilde != "fil" else "") + dato)
            return
        steder = self.app.steder
        if steder.kendt(gps) or not self.app.ind.get("stednavne"):
            self._saet_sted_tekst(f"{steder.tekst(gps)}\n{dato}")
            return
        self.config(cursor="watch")
        nr = self._sted_nr = getattr(self, "_sted_nr", 0) + 1
        reserve = f"{steder.tekst(gps)}\n{dato}"
        # Svarer opslaget ikke (eller fejler med None), bruges koordinaterne
        steder.slaa_op(gps, lambda n: self.after(0, self._saet_sted_tekst,
                                                 f"{n}\n{dato}" if n else reserve, nr))
        self.after(9000, self._saet_sted_tekst, reserve, nr)

    def _saet_sted_tekst(self, tekst, nr=None):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if nr is not None:
            if nr != getattr(self, "_sted_nr", None):
                return
            self._sted_nr = None
        self.config(cursor="")
        B, H = self.original.size
        st = max(14, min(B, H) / 22)
        linjer = tekst.count("\n") + 1
        self.husk()
        self.handlinger.append({"type": "tekst", "farve": "#ffffff", "kontur": "#000000",
                                "x": B * 0.03, "y": H - st * 1.35 * linjer - H * 0.03,
                                "tekst": tekst, "stoerrelse": st})
        self.aendret = True
        self.vaerktoej.set("flyt")
        self.skift_vaerktoej()
        self.tegn_alt()
        self.vaelg(len(self.handlinger) - 1)

    def anvend_stoerrelse(self):
        if self.valgt is None:
            return
        h = self.handlinger[self.valgt]
        self.husk()
        if h["type"] == "tekst":
            h["stoerrelse"] = self.tal(self.skrift, 36) / self.skala
        else:
            h["bredde"] = self.tal(self.tykkelse, 6) / self.skala
        self.tegn_alt()

    # --- valg ---
    def vaelg(self, i):
        self.valgt = i
        if i is not None:
            h = self.handlinger[i]
            self.vaelg_farve(h["farve"], anvend=False)
            if h["type"] == "tekst":
                self.skrift.set(max(1, round(h["stoerrelse"] * self.skala)))
            else:
                self.tykkelse.set(max(1, round(h["bredde"] * self.skala)))
        self.vis_markering()

    def vis_markering(self):
        self.c.delete("markering")
        if self.valgt is None:
            return
        bb = self.c.bbox(f"h{self.valgt}")
        if not bb:
            return
        x1, y1, x2, y2 = bb[0] - 6, bb[1] - 6, bb[2] + 6, bb[3] + 6
        self.c.create_rectangle(x1, y1, x2, y2, outline="#60a5fa", dash=(6, 4), width=2, tags="markering")
        for x, y in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
            self.c.create_rectangle(x - 4, y - 4, x + 4, y + 4, fill="white", outline="#2563eb", tags="markering")

    def find_ved(self, x, y):
        for item in reversed(self.c.find_overlapping(x - 5, y - 5, x + 5, y + 5)):
            for t in self.c.gettags(item):
                if t.startswith("h") and t[1:].isdigit():
                    return int(t[1:])
        bx, by = self.til_billede(x, y)
        for i in range(len(self.handlinger) - 1, -1, -1):
            h = self.handlinger[i]
            if h["type"] in ("firkant", "cirkel") and len(h["punkter"]) >= 2:
                x1, y1, x2, y2 = boks(h["punkter"][0], h["punkter"][-1])
                if x1 <= bx <= x2 and y1 <= by <= y2:
                    return i
        return None

    # --- tegning på skærmen ---
    def tegn_alt(self):
        cw, ch = max(10, self.c.winfo_width()), max(10, self.c.winfo_height())
        W, H = self.original.size
        self.skala = min((cw - 24) / W, (ch - 24) / H)
        vis_w, vis_h = max(1, int(W * self.skala)), max(1, int(H * self.skala))
        vis = self.forhaand.resize((vis_w, vis_h), Image.LANCZOS)
        self.fx, self.fy = (cw - vis_w) // 2, (ch - vis_h) // 2
        self.foto = ImageTk.PhotoImage(vis)
        self.c.delete("all")
        self.c.create_rectangle(self.fx - 1, self.fy - 1, self.fx + vis_w, self.fy + vis_h,
                                outline="#000000", width=1)
        self.c.create_image(self.fx, self.fy, image=self.foto, anchor="nw")
        for i, h in enumerate(self.handlinger):
            self.tegn_handling(h, ("fast", f"h{i}"))
        if self.valgt is not None and self.valgt >= len(self.handlinger):
            self.valgt = None
        self.vis_markering()

    def tegn_handling(self, h, tags):
        f = h["farve"]
        if h["type"] == "tekst":
            x, y = self.til_skaerm(h["x"], h["y"])
            skrift = ("Arial", -max(4, int(h["stoerrelse"] * self.skala)), "bold")
            if h.get("kontur"):
                k = max(1, int(h["stoerrelse"] * self.skala / 12))
                for dx, dy in ((-k, -k), (k, -k), (-k, k), (k, k), (0, -k), (0, k), (-k, 0), (k, 0)):
                    self.c.create_text(x + dx, y + dy, text=h["tekst"], fill=h["kontur"], anchor="nw",
                                       tags=tags, font=skrift)
            self.c.create_text(x, y, text=h["tekst"], fill=f, anchor="nw", tags=tags, font=skrift)
            return
        b = max(1, h["bredde"] * self.skala)
        pts = [self.til_skaerm(*p) for p in h["punkter"]]
        if h["type"] == "pen":
            if len(pts) == 1:
                x, y = pts[0]
                self.c.create_oval(x - b / 2, y - b / 2, x + b / 2, y + b / 2, fill=f, outline="", tags=tags)
            else:
                self.c.create_line(*[v for p in pts for v in p], fill=f, width=b,
                                   capstyle="round", joinstyle="round", tags=tags)
        elif len(pts) >= 2:
            if h["type"] == "pil":
                slut, trekant = pil_hoved(*pts[0], *pts[-1], b)
                self.c.create_line(*pts[0], *slut, fill=f, width=b, tags=tags)
                self.c.create_polygon(*[v for p in trekant for v in p], fill=f, outline="", tags=tags)
            elif h["type"] == "firkant":
                self.c.create_rectangle(*boks(pts[0], pts[-1]), outline=f, width=b, tags=tags)
            elif h["type"] == "cirkel":
                self.c.create_oval(*boks(pts[0], pts[-1]), outline=f, width=b, tags=tags)

    # --- tekst ---
    def spoerg_tekst(self, start=""):
        return simpledialog.askstring("Tekst", "Skriv teksten:", initialvalue=start, parent=self)

    def rediger_tekst(self, i):
        h = self.handlinger[i]
        ny = self.spoerg_tekst(h["tekst"])
        if ny is None:
            return
        self.husk()
        if ny.strip():
            h["tekst"] = ny
            self.valgt = i
        else:
            del self.handlinger[i]
            self.valgt = None
        self.tegn_alt()

    # --- mus ---
    def tryk(self, e):
        self.focus_set()
        v = self.vaerktoej.get()
        if v == "flyt":
            i = self.find_ved(e.x, e.y)
            self.vaelg(i)
            if i is not None:
                self.flytter = {"sidst": (e.x, e.y), "husket": False}
            return
        if v == "tekst":
            i = self.find_ved(e.x, e.y)
            if i is not None and self.handlinger[i]["type"] == "tekst":
                self.rediger_tekst(i)
                return
            x, y = self.til_billede(e.x, e.y)
            tekst = self.spoerg_tekst()
            if tekst and tekst.strip():
                self.husk()
                self.handlinger.append({"type": "tekst", "farve": self.farve, "x": x, "y": y,
                                        "tekst": tekst, "stoerrelse": self.tal(self.skrift, 36) / self.skala})
                self.tegn_alt()
            return
        x, y = self.til_billede(e.x, e.y)
        self.aktuel = {"type": v, "farve": self.farve,
                       "bredde": self.tal(self.tykkelse, 6) / self.skala, "punkter": [(x, y)]}
        self.tegn_handling(self.aktuel, ("midlertidig",))

    def traek(self, e):
        if self.flytter:
            sx, sy = self.flytter["sidst"]
            dx, dy = e.x - sx, e.y - sy
            if not dx and not dy:
                return
            if not self.flytter["husket"]:
                self.husk()
                self.flytter["husket"] = True
            self.flytter["sidst"] = (e.x, e.y)
            self.c.move(f"h{self.valgt}", dx, dy)
            self.c.move("markering", dx, dy)
            bx, by = dx / self.skala, dy / self.skala
            h = self.handlinger[self.valgt]
            if h["type"] == "tekst":
                h["x"] += bx
                h["y"] += by
            else:
                h["punkter"] = [(px + bx, py + by) for px, py in h["punkter"]]
            return
        if not self.aktuel:
            return
        p = self.til_billede(e.x, e.y)
        if self.aktuel["type"] == "pen":
            self.aktuel["punkter"].append(p)
        else:
            self.aktuel["punkter"] = [self.aktuel["punkter"][0], p]
        self.c.delete("midlertidig")
        self.tegn_handling(self.aktuel, ("midlertidig",))

    def slip(self, e):
        self.flytter = None
        h, self.aktuel = self.aktuel, None
        self.c.delete("midlertidig")
        if not h:
            return
        if h["type"] != "pen":
            if len(h["punkter"]) < 2:
                return
            (x1, y1), (x2, y2) = h["punkter"]
            if abs(x1 - x2) * self.skala < 4 and abs(y1 - y2) * self.skala < 4:
                return  # bare et klik – ingen figur
        self.husk()
        self.handlinger.append(h)
        i = len(self.handlinger) - 1
        self.tegn_handling(h, ("fast", f"h{i}"))

    def dobbeltklik(self, e):
        if self.vaerktoej.get() != "flyt":
            return
        i = self.find_ved(e.x, e.y)
        if i is not None and self.handlinger[i]["type"] == "tekst":
            self.flytter = None
            self.rediger_tekst(i)

    # --- fortryd / slet ---
    def fortryd(self):
        if self.historik:
            self.handlinger = self.historik.pop()
            self.aendret = bool(self.handlinger)
            self.valgt = None
            self.tegn_alt()

    def slet_valgt(self):
        if self.valgt is None:
            if self.vaerktoej.get() != "flyt":
                self.info.config(text="Vælg værktøjet Flyt og klik på det, du vil slette.")
            return
        self.husk()
        del self.handlinger[self.valgt]
        self.valgt = None
        self.tegn_alt()

    def ryd_alt(self):
        if self.handlinger and messagebox.askyesno("Ryd alt", "Fjern alt du har tegnet og skrevet?", parent=self):
            self.husk()
            self.handlinger = []
            self.valgt = None
            self.tegn_alt()

    # --- gem ---
    def gem(self, over):
        if not self.handlinger:
            messagebox.showinfo("Intet at gemme", "Du har ikke tegnet eller skrevet noget endnu.", parent=self)
            return False
        ext = os.path.splitext(self.sti)[1].lower()
        if over:
            if ext not in KAN_OVERSKRIVES:
                messagebox.showinfo("Gem som kopi",
                                    f"{ext.upper().lstrip('.')}-billeder kan kun gemmes som kopi (JPEG).",
                                    parent=self)
                return False
            if not messagebox.askyesno("Gem over originalen",
                                       "Originalbilledet bliver erstattet og kan ikke gendannes.\n\nFortsæt?",
                                       icon="warning", parent=self):
                return False
            maal = self.sti
        else:
            base = os.path.splitext(self.sti)[0]
            maal, i = f"{base} (redigeret).jpg", 2
            while os.path.exists(maal):
                maal, i = f"{base} (redigeret {i}).jpg", i + 1
        try:
            self.config(cursor="watch")
            self.update()
            billede = tegn_paa_billede(self.original, self.handlinger)
            fmt = {".png": "PNG", ".webp": "WEBP", ".bmp": "BMP"}.get(os.path.splitext(maal)[1].lower(), "JPEG")
            kw = {"quality": 95} if fmt in ("JPEG", "WEBP") else {}
            if self.exif and fmt in ("JPEG", "WEBP", "PNG"):
                kw["exif"] = self.exif
            tmp = maal + ".tmp"
            billede.save(tmp, fmt, **kw)
            os.replace(tmp, maal)
        except Exception as e:
            messagebox.showerror("Fejl", f"Billedet kunne ikke gemmes:\n{e}", parent=self)
            return False
        finally:
            self.config(cursor="")
        self.aendret = False
        self.info.config(text=f"✓ Gemt: {os.path.basename(maal)}")
        self.app.efter_redigering(maal, over)
        return True

    def luk(self):
        if self.aendret and self.handlinger:
            svar = messagebox.askyesnocancel("Gem ændringer?",
                                             "Vil du gemme det du har tegnet som en kopi af billedet?",
                                             parent=self)
            if svar is None:
                return
            if svar and not self.gem(over=False):
                return
        self.destroy()

def til_papirkurv(sti):
    """Lægger en fil i papirkurven (kan fortrydes). Returnerer True hvis det lykkedes."""
    sti = os.path.abspath(os.path.normpath(sti))
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                        ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL),
                        ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

        op = SHFILEOPSTRUCTW()
        op.wFunc = 3                                   # FO_DELETE
        op.pFrom = sti + "\0"                         # skal slutte med to nul-tegn
        op.fFlags = 0x40 | 0x10 | 0x4 | 0x400          # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
        res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return res == 0 and not op.fAnyOperationsAborted and not os.path.exists(sti)
    # andre systemer: flyt til en papirkurv-mappe i programmets indstillinger
    kurv = os.path.join(KONFIG_MAPPE, "Papirkurv")
    os.makedirs(kurv, exist_ok=True)
    dest = os.path.join(kurv, os.path.basename(sti))
    base, ext = os.path.splitext(dest)
    i = 1
    while os.path.exists(dest):
        dest, i = f"{base} ({i}){ext}", i + 1
    shutil.move(sti, dest)
    return True


def varighed_tekst(sek):
    sek = int(round(sek))
    t, rest = divmod(sek, 3600)
    m, s = divmod(rest, 60)
    return f"{t}:{m:02d}:{s:02d}" if t else f"{m}:{s:02d}"


def _windows_kort_sti(sti):
    """Kort 8.3-sti uden æøå o.l. – hjælper hvis videoafspilleren ikke kan åbne stien."""
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(sti, buf, 1024):
            return buf.value
    except Exception:
        pass
    return None


def video_ramme(sti):
    """Henter et billede fra videoen (ca. 1 sek. inde) og dens længde i sekunder."""
    if not ANSIGT_MULIGT:          # cv2 bruges også til video
        raise RuntimeError("opencv mangler")
    kandidater = [sti]
    if os.name == "nt" and not sti.isascii():
        kort = _windows_kort_sti(sti)
        if kort:
            kandidater.append(kort)
    for k in kandidater:
        cap = cv2.VideoCapture(k)
        try:
            if not cap.isOpened():
                continue
            fps = cap.get(cv2.CAP_PROP_FPS) or 0
            antal = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            varighed = antal / fps if fps > 0 and antal > 0 else None
            if varighed and varighed > 2:
                cap.set(cv2.CAP_PROP_POS_MSEC, 1000)
            ok, ramme = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, ramme = cap.read()
            if ok and ramme is not None:
                return Image.fromarray(ramme[:, :, ::-1]), varighed
        finally:
            cap.release()
    raise RuntimeError("videoen kunne ikke læses")


def tegn_videomaerke(img, varighed):
    """Tegner ▶ i midten og længden nede i hjørnet."""
    img = img.convert("RGBA")
    lag = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lag)
    w, h = img.size
    r = max(14, min(w, h) // 7)
    cx, cy = w // 2, h // 2
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(15, 23, 42, 165))
    d.polygon([(cx - r * 0.35, cy - r * 0.5), (cx - r * 0.35, cy + r * 0.5), (cx + r * 0.55, cy)],
              fill=(255, 255, 255, 240))
    if varighed:
        tekst = varighed_tekst(varighed)
        skrift = find_skrift(12)
        tb = d.textbbox((0, 0), tekst, font=skrift)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        x2, y2 = w - 6, h - 6
        d.rounded_rectangle([x2 - tw - 12, y2 - th - 10, x2, y2], radius=5, fill=(15, 23, 42, 200))
        d.text((x2 - tw - 6, y2 - th - 5 - tb[1]), tekst, font=skrift, fill="white")
    return Image.alpha_composite(img, lag)


def lav_video_miniature(sti):
    try:
        ramme, varighed = video_ramme(sti)
        ramme.thumbnail((MINI, MINI))
    except Exception:
        ramme, varighed = Image.new("RGB", (MINI, int(MINI * 0.62)), "#334155"), None
    return tegn_videomaerke(ramme, varighed)


KOPI_ENDELSE = re.compile(r"(?i)(\s*\(\d+\)|\s+\d{1,2}|\s*-\s*kopi(\s*\(\d+\))?|\s*-\s*copy(\s*\(\d+\))?)$")


def ligner_kopi(sti):
    """True hvis filnavnet ligner en kopi: 'billede 1.heic', 'billede (2).jpg', 'billede - Kopi.jpg'."""
    return bool(KOPI_ENDELSE.search(os.path.splitext(os.path.basename(sti))[0]))


def fil_hash(sti):
    import hashlib
    h = hashlib.md5()
    with open(sti, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def find_dubletter(fundet):
    """Finder filer med præcis samme indhold. Returnerer (unikke, skjulte) – originalen beholdes:
    den uden ' 1'/' (1)'/' - Kopi' i navnet, ellers den ældste."""
    efter_str = {}
    for r in fundet:
        efter_str.setdefault(r[2], []).append(r)
    skjulte = set()
    for gruppe in efter_str.values():
        if len(gruppe) < 2:
            continue
        efter_hash = {}
        for r in gruppe:
            try:
                st = os.stat(r[1])
                if getattr(st, "st_file_attributes", 0) & I_SKYEN:
                    continue            # ligger kun i skyen – hent den ikke ned bare for at sammenligne
                efter_hash.setdefault(fil_hash(r[1]), []).append((r, st.st_mtime))
            except OSError:
                continue
        for ens in efter_hash.values():
            if len(ens) < 2:
                continue
            ens.sort(key=lambda x: (ligner_kopi(x[0][1]), x[1], len(os.path.basename(x[0][1]))))
            for r, _ in ens[1:]:
                skjulte.add(r[1])
    return [r for r in fundet if r[1] not in skjulte], [r for r in fundet if r[1] in skjulte]


def lav_miniature(sti):
    if er_video(sti):
        return lav_video_miniature(sti)
    with Image.open(sti) as img:
        img.draft("RGB", (MINI * 2, MINI * 2))  # hurtigere for store JPEG
        img = ImageOps.exif_transpose(img)
        img.thumbnail((MINI, MINI))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        return img.copy()


# ---------- følgesedler: læs tekst, find leverandør / dato / sagsnummer ----------
DOKUMENTTYPER = (".pdf",)
MAANED_KORT = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "may": 5, "jun": 6, "jul": 7,
               "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "dec": 12}
FIRMA_ENDELSER = re.compile(r"\b(a/s|aps|i/s|k/s|ivs|p/s|amba|a\.m\.b\.a\.|ab|gmbh|as|oy|ltd)\b\.?", re.I)


def _ocr_windows(pil):
    """Windows' indbyggede tekstgenkendelse (offline). Returnerer tekst eller None."""
    if os.name != "nt":
        return None
    try:
        import asyncio
        try:
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
            from winrt.windows.storage.streams import DataWriter
        except ImportError:
            from winsdk.windows.media.ocr import OcrEngine
            from winsdk.windows.globalization import Language
            from winsdk.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
            from winsdk.windows.storage.streams import DataWriter
        motor = None
        for tag in ("da-DK", "da", "nb-NO", "en-US", "en-GB"):
            try:
                sprog = Language(tag)
                if OcrEngine.is_language_supported(sprog):
                    motor = OcrEngine.try_create_from_language(sprog)
                    if motor:
                        break
            except Exception:
                continue
        if motor is None:
            motor = OcrEngine.try_create_from_user_profile_languages()
        if motor is None:
            return None
        img = pil.convert("RGBA")
        maks = int(getattr(OcrEngine, "max_image_dimension", 4000) or 4000)
        if max(img.size) > maks:
            img.thumbnail((maks, maks))
        skriver = DataWriter()
        skriver.write_bytes(img.tobytes())
        bmp = SoftwareBitmap.create_copy_from_buffer(skriver.detach_buffer(), BitmapPixelFormat.RGBA8,
                                                     img.width, img.height)

        async def koer():
            return await motor.recognize_async(bmp)

        resultat = asyncio.run(koer())
        return "\n".join(linje.text for linje in resultat.lines)
    except Exception:
        return None


def _ocr_tesseract(pil):
    try:
        import pytesseract
        if os.name == "nt" and not shutil.which("tesseract"):
            for kandidat in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                             r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
                if os.path.exists(kandidat):
                    pytesseract.pytesseract.tesseract_cmd = kandidat
        sprog = "dan+eng" if "dan" in pytesseract.get_languages(config="") else "eng"
        return pytesseract.image_to_string(pil, lang=sprog)
    except Exception:
        return None


def ocr_billede(pil):
    """Læser teksten i et billede. Prøver Windows-OCR først, ellers Tesseract."""
    pil = pil.convert("RGB")
    if max(pil.size) < 1600:  # små billeder læses bedre i større størrelse
        f = 1600 / max(pil.size)
        pil = pil.resize((int(pil.width * f), int(pil.height * f)), Image.LANCZOS)
    for motor in (_ocr_windows, _ocr_tesseract):
        tekst = motor(pil)
        if tekst and tekst.strip():
            return tekst
    return ""


def laes_foelgeseddel(sti):
    """Returnerer (tekst, forhåndsvisning som PIL-billede) for et billede eller en PDF."""
    if sti.lower().endswith(".pdf"):
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(sti)
        try:
            tekst_dele = []
            for i in range(min(len(pdf), 5)):
                side = pdf[i]
                tp = side.get_textpage()
                tekst_dele.append(tp.get_text_range())
                tp.close()
            tekst = "\n".join(tekst_dele)
            forside = pdf[0].render(scale=200 / 72).to_pil().convert("RGB")
            if len(re.sub(r"\s", "", tekst)) < 30:     # scannet PDF uden tekst -> læs billedet
                tekst = ocr_billede(forside)
        finally:
            pdf.close()
        return tekst, forside
    with Image.open(sti) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
    return ocr_billede(img), img


def _dato_point(t):
    if re.search(r"forfald|betal|due|udløb|frist", t):
        return -4
    if re.search(r"lever|delivery|afsendt|udlever", t):
        return 5
    if re.search(r"ordre|order|bestil", t):
        return 1
    if re.search(r"følgesed|foelgesed|f.lgesed", t):
        return 4
    if re.search(r"dato|date|datum", t):
        return 3
    return None


def ret_ocr_tal(linje):
    """Retter typiske læsefejl i tal der ligner datoer: O->0, l/I/|->1 (fx 'O6-04-2O26')."""
    def ret(m):
        t = m.group(0)
        if sum(c.isdigit() for c in t) < 3:
            return t
        return t.translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"}))
    return re.sub(r"(?<![A-Za-zÆØÅæøå])[\dOoIl|]{1,4}(?:\s?[.\-/,]\s?[\dOoIl|]{1,4}){2}(?![A-Za-zÆØÅæøå])", ret, linje)


def find_dato(tekst):
    """Finder datoen på sedlen. Datoer ved ord som 'Leveringsdato'/'Dato' foretrækkes."""
    kandidater = []
    linjer = [ret_ocr_tal(l) for l in tekst.splitlines()]
    sep = r"\s?[.\-/,]\s?"
    for nr, linje in enumerate(linjer):
        lav = linje.lower()
        # 06-04-26, 6-4-26, 06.04.2026, 6/4-26, 06,04,26, 06 - 04 - 26
        for m in re.finditer(r"(?<![\d.,])(\d{1,2})" + sep + r"(\d{1,2})" + sep + r"(\d{4}|\d{2})(?![\d,]|\.\d)", linje):
            kandidater.append((nr, m.start(), int(m.group(1)), int(m.group(2)), int(m.group(3))))
        # 6/4 2026, 6-4 2026
        for m in re.finditer(r"(?<![\d.,])(\d{1,2})[.\-/](\d{1,2})\s+(20\d{2})(?!\d)", linje):
            kandidater.append((nr, m.start(), int(m.group(1)), int(m.group(2)), int(m.group(3))))
        # 2026-04-06
        for m in re.finditer(r"(?<!\d)(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})(?!\d)", linje):
            kandidater.append((nr, m.start(), int(m.group(3)), int(m.group(2)), int(m.group(1))))
        # 6. april 2026, 6 apr. 26, 06-apr-26
        for m in re.finditer(r"(?<!\d)(\d{1,2})[.\s\-]*(jan|feb|mar|apr|maj|may|jun|jul|aug|sep|okt|oct|nov|dec)"
                             r"[a-zæøå]*[.\s\-]*(\d{4}|\d{2})(?!\d)", lav):
            kandidater.append((nr, m.start(), int(m.group(1)), MAANED_KORT[m.group(2)], int(m.group(3))))
        # 060426 / 06042026 – kun lige efter et ord som 'Dato'
        for m in re.finditer(r"(?<![\d.,])(\d{2})(\d{2})(20\d{2}|\d{2})(?![\d,]|\.\d)", linje):
            if (_dato_point(linje[:m.start()].lower()) or 0) > 0:
                kandidater.append((nr, m.start(), int(m.group(1)), int(m.group(2)), int(m.group(3))))
    bedst, bedst_point = None, -99
    for nr, pos, d, mth, y in kandidater:
        if y < 100:
            y += 2000
        try:
            dato = datetime.date(y, mth, d)
        except ValueError:
            continue
        if not 2000 <= y <= datetime.date.today().year + 1:
            continue
        point = _dato_point(linjer[nr][:pos].lower())
        if point is None:   # intet ord foran datoen på samme linje -> se på linjen over
            point = (_dato_point((linjer[nr - 1] if nr else "").lower()) or 0) - 2
        point -= nr * 0.01   # tidligt på sedlen er bedre ved uafgjort
        if point > bedst_point:
            bedst, bedst_point = dato, point
    return bedst


SAG_ORD = [   # i prioriteret rækkefølge – jeres egen reference står typisk ved "Deres ref."
    r"(?:deres|jeres|kunde|kundens)\s*ref(?:erence)?\.?(?:\s*(?:nr|nummer))?\.?",
    r"rekv(?:isition)?\.?\s*(?:nr|nummer|no)?\.?",
    r"sags?\s*(?:nr|nummer|no)\.?", r"sag", r"projekt\s*(?:nr|nummer|no)?\.?", r"byggesag",
    r"ordre\s*ref\.?", r"ref(?:erence)?\.?\s*(?:nr|nummer)?\.?", r"job\s*(?:nr|no)?\.?", r"mrk\.?|mærket",
]


def find_sagsnummer(tekst, cifre=5, filnavn=""):
    """Finder sagsnummeret (altid `cifre` cifre). Returnerer (nummer, sikker).
    1) tal med præcis det antal cifre ved et ord som 'Deres ref.', 'Rekv.', 'Sag' (evt. på linjen under)
    2) det eneste tal på sedlen med det antal cifre
    3) et tal med det antal cifre i filnavnet."""
    tal = r"(?<![\d.,])(\d{%d})(?![\d,]|\.\d)" % cifre
    for ord_ in SAG_ORD:
        for m in re.finditer(r"(?i)(?<![a-zæøå])(?:" + ord_ + r")[^\d\n]{0,20}(?:\n[^\d\n]{0,20})?" + tal, tekst):
            return m.group(1), True
    alle = []
    for m in re.finditer(tal, tekst):
        if m.group(1) not in alle:
            alle.append(m.group(1))
    if len(alle) == 1:
        return alle[0], False
    m = re.search(r"(?<!\d)(\d{%d})(?!\d)" % cifre, os.path.splitext(os.path.basename(filnavn))[0])
    if m:
        return m.group(1), False
    return None, False


def find_cvr(tekst):
    m = re.search(r"(?i)\b(?:cvr|se|vat|moms)\s*[-.]?\s*(?:nr|nummer|no)?\.?\s*[:.]?\s*(?:dk)?[\s-]*"
                  r"(\d{2}\s?\d{2}\s?\d{2}\s?\d{2})\b", tekst)
    return re.sub(r"\s", "", m.group(1)) if m else None


def find_leverandoer(tekst, leverandoerer, ignorer=()):
    """Returnerer (navn, kendt). Kendte leverandører genkendes på navn eller CVR-nummer."""
    lav = tekst.lower()
    cvr = find_cvr(tekst)
    for lev in leverandoerer:
        if cvr and cvr in lev.get("cvr", []):
            return lev["navn"], True
    bedst = None
    for lev in leverandoerer:
        for noegle in [lev["navn"]] + lev.get("noegler", []):
            k = noegle.lower().strip()
            if len(k) >= 3 and re.search(r"(?<![a-zæøå0-9])" + re.escape(k) + r"(?![a-zæøå0-9])", lav):
                pos = lav.find(k)
                if bedst is None or pos < bedst[0]:
                    bedst = (pos, lev["navn"])
    if bedst:
        return bedst[1], True
    # gæt 1: leverandørens hjemmeside / e-mail (www.davidsen.dk -> Davidsen)
    ignorer = {i.lower() for i in ignorer}
    linjer = [l.strip() for l in tekst.splitlines() if l.strip()]
    almindelige = {"gmail", "hotmail", "outlook", "live", "yahoo", "icloud", "mail", "jubii", "msn", "me"}
    for dom in re.findall(r"(?i)(?:www\.|@)([a-z0-9æøå\-]{3,})\.(?:dk|com|se|no|de|eu|net|nu|org)\b", tekst):
        dom = dom.lower()
        if dom in almindelige or dom in ignorer:
            continue
        for l in linjer:
            m = FIRMA_ENDELSER.search(l)
            if m and dom.replace("-", "") in l.lower().replace("-", "").replace(" ", ""):
                start = l.lower().find(dom.split("-")[0])     # start ved firmanavnet, ikke ved støj foran
                navn = l[max(0, start):m.start()].strip(" ,.-·|:")
                if navn and navn.lower() not in ignorer:
                    return navn[:40], False
        return dom.capitalize(), False
    # gæt 2: første linje med firmaendelse (A/S, ApS …), ellers første linje med et rigtigt ord
    gode = [l for l in linjer[:25] if l.lower() not in ignorer
            and not re.search(r"(?i)følgesed|foelgesed|f.lgesed|faktura|side \d|dato|kunde|lever(ing|es)", l)]
    for l in gode:
        m = FIRMA_ENDELSER.search(l)
        if m and re.search(r"[A-Za-zÆØÅæøå]{3}", l):
            navn = l[:m.start()].strip(" ,.-·|:") or FIRMA_ENDELSER.sub("", l).strip(" ,.-·|:")
            if navn:
                return navn[:40], False
    for l in gode:
        if re.fullmatch(r"[A-Za-zÆØÅæøå][A-Za-zÆØÅæøå&.\- ]{2,39}", l):
            return l, False
    return "", False


def sikkert_navn(tekst):
    tekst = re.sub(r'[\\/:*?"<>|]', "-", tekst).strip(" .")
    return re.sub(r"\s+", " ", tekst)[:80]


def foelgeseddel_sti(rod, leverandoer, dato, sag, ext):
    """Med sagsnummer:  År\\måned\\Sag 12345.pdf  (alle sedler for sagen i måneden samlet – ingen ekstra mappe)
    Uden sagsnummer: År\\måned\\Uden sagsnummer\\Leverandør dd-mm-åååå.ext"""
    maaned = os.path.join(rod, str(dato.year), MAANEDER[dato.month - 1].lower())
    if sag:
        return maaned, f"Sag {sikkert_navn(sag)}.pdf"
    navn = f"{sikkert_navn(leverandoer) or 'Ukendt leverandør'} {dato.strftime('%d-%m-%Y')}"
    return os.path.join(maaned, "Uden sagsnummer"), navn + ext.lower()


def pdf_sider(sti):
    try:
        import pypdfium2 as pdfium
        with open(sti, "rb") as f:
            pdf = pdfium.PdfDocument(f.read())
        n = len(pdf)
        pdf.close()
        return n
    except Exception:
        return 0


def andre_med_sag(maaned, sag, samlet):
    """Andre sedler i månedens mappe med samme sagsnummer, som skal samles ind i sagens PDF:
    løse filer i måneden med nummeret i navnet (og evt. filer i en gammel 'Sag 12345'-mappe)."""
    typer = BILLEDTYPER + DOKUMENTTYPER
    fundet = []
    sag_mappe = os.path.join(maaned, f"Sag {sikkert_navn(sag)}")
    for mappe, kun_med_nummer in ((sag_mappe, False), (maaned, True)):
        try:
            navne = sorted(os.listdir(mappe))
        except OSError:
            continue
        for n in navne:
            sti = os.path.join(mappe, n)
            if not os.path.isfile(sti) or not n.lower().endswith(typer) or n.endswith(".tmp"):
                continue
            if os.path.normcase(sti) == os.path.normcase(samlet):
                continue
            if kun_med_nummer and not re.search(r"(?<!\d)" + re.escape(sag) + r"(?!\d)", n):
                continue
            fundet.append(sti)
    return fundet


def tilfoej_til_pdf(samlet, kilder):
    """Lægger kilderne (billeder og PDF'er) ind som nye sider bagerst i den samlede PDF."""
    import pypdfium2 as pdfium
    if os.path.exists(samlet):
        with open(samlet, "rb") as f:
            ny = pdfium.PdfDocument(f.read())
    else:
        ny = pdfium.PdfDocument.new()
    try:
        for kilde in kilder:
            if kilde.lower().endswith(".pdf"):
                with open(kilde, "rb") as f:
                    data = f.read()
            else:
                tmp_pdf = samlet + ".side.tmp"
                gem_som_pdf(kilde, tmp_pdf)
                with open(tmp_pdf, "rb") as f:
                    data = f.read()
                os.remove(tmp_pdf)
            src = pdfium.PdfDocument(data)
            ny.import_pages(src)
            src.close()
        tmp = samlet + ".tmp"
        ny.save(tmp)
    finally:
        ny.close()
    os.replace(tmp, samlet)


def gem_som_pdf(sti, dest):
    """Laver et billede (fx iPhone-foto af en følgeseddel) om til en PDF i fornuftig størrelse."""
    with Image.open(sti) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((3000, 3000), Image.LANCZOS)
    dpi = max(img.size) / 11.69          # så siden svarer til A4 (29,7 cm på den lange led)
    tmp = dest + ".tmp"
    img.save(tmp, "PDF", resolution=dpi, quality=85)
    os.replace(tmp, dest)


def laes_dato_felt(tekst):
    """Læser en dato skrevet i hånden: 06-04-26, 6-4-26, 06.04.2026, 6/4 2026, 060426 …"""
    tekst = (tekst or "").strip()
    m = re.fullmatch(r"(\d{1,2})\s*[.\-/, ]\s*(\d{1,2})\s*[.\-/, ]\s*(\d{2}|\d{4})", tekst) or \
        re.fullmatch(r"(\d{2})(\d{2})(\d{2}|\d{4})", tekst)
    if not m:
        return None
    d, mth, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    try:
        return datetime.date(y, mth, d)
    except ValueError:
        return None


# ---------- søgeregister over følgesedler ----------
INDEKS_NAVN = "foelgesedler-register.json"


def indeks_sti(rod):
    return os.path.join(rod, INDEKS_NAVN)


def laes_indeks(rod):
    d = laes_json(indeks_sti(rod), {})
    filer = d.setdefault("filer", {})
    # Windows skelner ikke mellem 'Juni' og 'juni' – saml dobbelte nøgler til filens rigtige navn
    rene = {}
    for noegle, info in filer.items():
        sti = os.path.join(rod, noegle)
        ny = rel_sti(rod, sti) if os.path.exists(sti) else noegle
        gammel = rene.get(ny)
        if gammel is None or info.get("mtime", 0) >= gammel.get("mtime", 0):
            rene[ny] = info
    d["filer"] = rene
    return d


def gem_indeks(rod, d):
    skriv_json(indeks_sti(rod), d)


def rel_sti(rod, sti):
    """Stien i forhold til følgeseddel-mappen – med filens rigtige store/små bogstaver,
    så 'Juni' og 'juni' (samme mappe i Windows) ikke giver to forskellige poster."""
    return os.path.relpath(os.path.realpath(sti), os.path.realpath(rod))


def flyt_ind_i_sag(rod, d, sti, maal, sag, poster):
    """Lægger en fil (alle dens sider) bagerst i en sags-PDF og opdaterer registret."""
    os.makedirs(os.path.dirname(maal), exist_ok=True)
    start = pdf_sider(maal) + 1 if os.path.exists(maal) else 1
    maal_poster = d["filer"].get(rel_sti(rod, maal), {}).get("poster", []) if os.path.exists(maal) else []
    tilfoej_til_pdf(maal, [sti])
    nye = [dict(p, side=p["side"] + start - 1, sag=sag) for p in poster]
    d["filer"].pop(rel_sti(rod, sti), None)
    registrer_fil(rod, d, maal, maal_poster + nye)
    til_papirkurv(sti)
    ryd_tomme_op(os.path.dirname(sti), rod)


def antal_sider(sti):
    return pdf_sider(sti) if sti.lower().endswith(".pdf") else 1


def saet_bogmaerker(sti, poster):
    """Bogmærker i PDF'en ('Davidsen 24-04-2026' -> side 3), så man kan hoppe rundt i en læser."""
    if not sti.lower().endswith(".pdf") or not poster:
        return
    try:
        import io
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return
    try:
        with open(sti, "rb") as f:
            reader = PdfReader(io.BytesIO(f.read()))
        w = PdfWriter()
        w.append(reader, import_outline=False)
        for p in sorted(poster, key=lambda p: p["side"]):
            titel = " ".join(x for x in (p.get("lev") or "Ukendt leverandør", p.get("dato") or "") if x)
            if 1 <= p["side"] <= len(w.pages):
                w.add_outline_item(titel, p["side"] - 1)
        w.page_mode = "/UseOutlines"     # PDF-læseren viser bogmærkerne, når filen åbnes
        tmp = sti + ".tmp"
        with open(tmp, "wb") as f:
            w.write(f)
        os.replace(tmp, sti)
    except Exception as e:
        log_fejl(f"Bogmærker i {sti}: {e}")


def seddel_noegle(p):
    """Genkender den samme seddel, når en sags-PDF læses igen (fx når en ny side lægges bagerst)."""
    t = re.sub(r"\s+", " ", p.get("tekst") or "").strip()[:300]
    return t or ("", p.get("lev") or "", p.get("dato") or "")


def registrer_fil(rod, d, sti, poster):
    # husk hvornår hver seddel kom ind i arkivet (til fanen 'Sidste nye sedler')
    gammel = d["filer"].get(rel_sti(rod, sti))
    gamle = {seddel_noegle(p): p.get("tilfoejet") for p in (gammel or {}).get("poster", [])}
    nu = time.time()
    for p in poster:
        if p.get("tilfoejet"):
            continue
        k = seddel_noegle(p)
        if k in gamle:
            if gamle[k]:
                p["tilfoejet"] = gamle[k]
        else:
            p["tilfoejet"] = nu
    saet_bogmaerker(sti, poster)
    try:
        mtime = os.stat(sti).st_mtime
    except OSError:
        return
    d["filer"][rel_sti(rod, sti)] = {"mtime": mtime, "poster": poster}


def side_tekster(sti):
    """Teksten på hver side af en PDF (læses fra billedet, hvis siden er scannet) eller et billede."""
    if not sti.lower().endswith(".pdf"):
        with Image.open(sti) as img:
            img = ImageOps.exif_transpose(img).convert("RGB")
        return [ocr_billede(img)]
    import pypdfium2 as pdfium
    with open(sti, "rb") as f:
        pdf = pdfium.PdfDocument(f.read())
    tekster = []
    try:
        for i in range(len(pdf)):
            side = pdf[i]
            tp = side.get_textpage()
            t = tp.get_text_range()
            tp.close()
            if len(re.sub(r"\s", "", t)) < 30:
                t = ocr_billede(side.render(scale=200 / 72).to_pil().convert("RGB"))
            tekster.append(t)
    finally:
        pdf.close()
    return tekster


def analyser_fil(sti, leverandoerer, ignorer=(), cifre=5, sag_fra_mappe=""):
    """Finder sedlerne i en fil (en samlet PDF kan indeholde mange). Sider uden kendt
    leverandør og uden dato regnes som fortsættelse af sedlen før."""
    poster = []
    for i, tekst in enumerate(side_tekster(sti), 1):
        lev, kendt = find_leverandoer(tekst, leverandoerer, ignorer)
        dato = find_dato(tekst)
        sag = sag_fra_mappe or find_sagsnummer(tekst, cifre)[0]   # 'Sag'-mappen bestemmer
        if poster and not kendt and not dato:
            poster[-1]["sider"] += 1
            poster[-1]["tekst"] = (poster[-1]["tekst"] + "\n" + tekst)[:6000]
            continue
        poster.append({"side": i, "sider": 1, "lev": lev, "dato": dato.strftime("%d-%m-%Y") if dato else "",
                       "sag": sag or "", "tekst": tekst[:6000], "kilde": os.path.basename(sti)})
    return poster


def sag_fra_mappenavn(sti):
    """Sagsnummeret fra en (gammel) 'Sag 12345'-mappe eller fra filnavnet 'Sag 12345.pdf'."""
    m = re.search(r"Sag (\w+)", os.path.dirname(sti)) or \
        re.match(r"(?i)Sag (\w+)", os.path.basename(sti))
    return m.group(1) if m else ""


def migrer_sag_mapper(rod):
    """Fra version 5.6 ligger sags-PDF'en direkte i måneden (År\\måned\\Sag 12345.pdf).
    Flytter indholdet af gamle 'Sag 12345'-mapper op i måneden, retter registret og sletter de tomme mapper.
    Ligger der allerede en 'Sag 12345.pdf' i måneden, lægges siderne bagerst i den. Returnerer antal flyttede filer."""
    if not rod or not os.path.isdir(rod):
        return 0
    maaneder = {m.lower() for m in MAANEDER}
    gamle = []
    for aar in os.listdir(rod):
        aar_sti = os.path.join(rod, aar)
        if not (re.fullmatch(r"(19|20)\d\d", aar) and os.path.isdir(aar_sti)):
            continue
        for md in os.listdir(aar_sti):
            md_sti = os.path.join(aar_sti, md)
            if md.lower() not in maaneder or not os.path.isdir(md_sti):
                continue
            for sm in os.listdir(md_sti):
                if re.fullmatch(r"(?i)sag \w+", sm) and os.path.isdir(os.path.join(md_sti, sm)):
                    gamle.append((md_sti, os.path.join(md_sti, sm), sm[4:]))
    if not gamle:
        return 0
    d = laes_indeks(rod)
    flyttet = 0
    for md_sti, sag_mappe, sag in gamle:
        for navn in sorted(os.listdir(sag_mappe)):
            kilde = os.path.join(sag_mappe, navn)
            if not os.path.isfile(kilde) or navn.lower() in SKRALD or navn.endswith(".tmp"):
                continue
            maal = os.path.join(md_sti, navn)
            try:
                info = d["filer"].get(rel_sti(rod, kilde), {})
                if os.path.exists(maal) and navn.lower().endswith(".pdf") and \
                        re.fullmatch(r"(?i)sag \w+\.pdf", navn):
                    # sagens PDF findes allerede i måneden -> læg siderne bagerst i den
                    flyt_ind_i_sag(rod, d, kilde, maal, sag, info.get("poster", []))
                else:
                    base, ext = os.path.splitext(maal)
                    k = 2
                    while os.path.exists(maal):
                        maal, k = f"{base} ({k}){ext}", k + 1
                    gammel_rel = rel_sti(rod, kilde)
                    shutil.move(kilde, maal)
                    post = d["filer"].pop(gammel_rel, None)
                    if post is not None:
                        try:
                            post["mtime"] = os.stat(maal).st_mtime
                        except OSError:
                            pass
                        d["filer"][rel_sti(rod, maal)] = post
                flyttet += 1
            except Exception as e:
                log_fejl(f"Flyt {kilde} op i måneden: {e}")
        ryd_tomme_op(sag_mappe, md_sti)
    gem_indeks(rod, d)
    return flyttet


class ZoomBillede(tk.Frame):
    """Billedvisning med zoom (musehjul/knapper/dobbeltklik) og flyt (træk)."""

    def __init__(self, forael, dobbelt_aabner=None):
        super().__init__(forael, bg="#17153d")
        zl = tk.Frame(self, bg="#100e2e")
        zl.pack(fill="x")
        knap = dict(bg="#3d3890", fg="white", activebackground="#4a45a8", activeforeground="white",
                    relief="flat", bd=0, font=(SKRIFT, 11, "bold"), cursor="hand2")
        tk.Button(zl, text="−", width=3, command=lambda: self.zoom_til(self.zoom / 1.4), **knap).pack(
            side="left", padx=(10, 2), pady=6)
        tk.Button(zl, text="+", width=3, command=lambda: self.zoom_til(self.zoom * 1.4), **knap).pack(
            side="left", padx=2, pady=6)
        knap["font"] = (SKRIFT, 9, "bold")
        tk.Button(zl, text="Hele siden", command=self.nulstil, **knap).pack(side="left", padx=(6, 2), pady=6, ipadx=8)
        self.zoom_tekst = tk.Label(zl, text="", bg="#100e2e", fg="#e7e5e4", font=(SKRIFT, 9, "bold"), width=6)
        self.zoom_tekst.pack(side="left", padx=6)
        self.c = tk.Canvas(self, bg="#17153d", highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Configure>", lambda e: self.tegn())
        self.c.bind("<MouseWheel>", self.hjul)
        self.c.bind("<Button-4>", lambda e: self.hjul(e, 120))
        self.c.bind("<Button-5>", lambda e: self.hjul(e, -120))
        self.c.bind("<ButtonPress-1>", lambda e: setattr(self, "_traek", (e.x, e.y)))
        self.c.bind("<B1-Motion>", self.traek)
        self.c.bind("<Double-Button-1>", self.dobbeltklik)
        self.billede, self.tekst, self.foto = None, "", None
        self.zoom, self.centrum, self.vis = 1.0, None, (1.0, 0, 0)
        self._paen = None

    def saet(self, billede, tekst=""):
        self.billede, self.tekst = billede, tekst
        self.zoom, self.centrum = 1.0, None
        self.tegn()

    def tegn(self, hurtig=False):
        self.c.delete("all")
        cw, ch = max(10, self.c.winfo_width()), max(10, self.c.winfo_height())
        if self.billede is None:
            if self.tekst:
                self.c.create_text(cw // 2, ch // 2, text=self.tekst, fill="#a8a29e", font=(SKRIFT, 11))
            self.zoom_tekst.config(text="")
            return
        bund = 30 if self.tekst else 0
        W, H = self.billede.size
        skala = min((cw - 20) / W, (ch - 20 - bund) / H) * self.zoom
        cx, cy = self.centrum or (W / 2, H / 2)
        vw, vh = cw / skala, (ch - bund) / skala
        cx = W / 2 if vw >= W else min(max(cx, vw / 2), W - vw / 2)
        cy = H / 2 if vh >= H else min(max(cy, vh / 2), H - vh / 2)
        self.centrum = (cx, cy)
        ox, oy = cw / 2 - cx * skala, (ch - bund) / 2 - cy * skala
        self.vis = (skala, ox, oy)
        x0, y0 = max(0, -ox / skala), max(0, -oy / skala)
        x1, y1 = min(W, (cw - ox) / skala), min(H, (ch - bund - oy) / skala)
        if x1 > x0 and y1 > y0:
            udsnit = self.billede.crop((int(x0), int(y0), int(x1 + 1), int(y1 + 1)))
            udsnit = udsnit.resize((max(1, int(udsnit.width * skala)), max(1, int(udsnit.height * skala))),
                                   Image.BILINEAR if hurtig else Image.LANCZOS)
            self.foto = ImageTk.PhotoImage(udsnit)
            self.c.create_image(ox + int(x0) * skala, oy + int(y0) * skala, image=self.foto, anchor="nw")
        if self.tekst:
            self.c.create_rectangle(0, ch - bund, cw, ch, fill="#17153d", outline="")
            self.c.create_text(cw // 2, ch - bund // 2, text=self.tekst, fill="#e7e5e4", font=(SKRIFT, 10, "bold"))
        self.zoom_tekst.config(text=f"{round(self.zoom * 100)}%")
        self.c.config(cursor="fleur" if self.zoom > 1.001 else "")
        if hurtig:
            if self._paen:
                self.after_cancel(self._paen)
            self._paen = self.after(180, self.tegn)

    def zoom_til(self, ny, x=None, y=None):
        if self.billede is None:
            return
        ny = min(max(ny, 1.0), 12.0)
        skala, ox, oy = self.vis
        if x is None:
            x, y = self.c.winfo_width() / 2, self.c.winfo_height() / 2
        px, py = (x - ox) / skala, (y - oy) / skala
        ny_skala = skala / self.zoom * ny
        self.zoom = ny
        cw = self.c.winfo_width()
        ch = self.c.winfo_height() - (30 if self.tekst else 0)
        self.centrum = (px - (x - cw / 2) / ny_skala, py - (y - ch / 2) / ny_skala)
        self.tegn(hurtig=True)

    def nulstil(self):
        self.zoom, self.centrum = 1.0, None
        self.tegn()

    def hjul(self, e, delta=None):
        delta = e.delta if delta is None else delta
        self.zoom_til(self.zoom * (1.25 if delta > 0 else 1 / 1.25), e.x, e.y)
        return "break"

    def traek(self, e):
        if self.billede is None or self.zoom <= 1.001 or not getattr(self, "_traek", None):
            return
        dx, dy = e.x - self._traek[0], e.y - self._traek[1]
        self._traek = (e.x, e.y)
        cx, cy = self.centrum
        self.centrum = (cx - dx / self.vis[0], cy - dy / self.vis[0])
        self.tegn(hurtig=True)

    def dobbeltklik(self, e):
        if self.zoom > 1.001:
            self.nulstil()
        else:
            self.zoom_til(2.5, e.x, e.y)


# ---------- ret en følgeseddel i registret (og flyt siderne, hvis sag/måned ændres) ----------
def pdf_fra_sider(kilde, sider0):
    """Bytes for en ny PDF med de angivne sider (0-baseret) fra kilden (PDF eller billede)."""
    import io
    import pypdfium2 as pdfium
    if kilde.lower().endswith(".pdf"):
        with open(kilde, "rb") as f:
            src = pdfium.PdfDocument(f.read())
    else:
        tmp = kilde + ".side.tmp"
        gem_som_pdf(kilde, tmp)
        with open(tmp, "rb") as f:
            src = pdfium.PdfDocument(f.read())
        os.remove(tmp)
    ny = pdfium.PdfDocument.new()
    ny.import_pages(src, pages=list(sider0))
    buf = io.BytesIO()
    ny.save(buf)
    ny.close()
    src.close()
    return buf.getvalue()


def fjern_sider(sti, sider0):
    """Fjerner sider (0-baseret) fra en PDF. Returnerer antal sider tilbage."""
    import pypdfium2 as pdfium
    with open(sti, "rb") as f:
        pdf = pdfium.PdfDocument(f.read())
    for i in sorted(sider0, reverse=True):
        pdf.del_page(i)
    n = len(pdf)
    if n:
        tmp = sti + ".tmp"
        pdf.save(tmp)
        pdf.close()
        os.replace(tmp, sti)
    else:
        pdf.close()
    return n


def ryd_poster(poster, n_sider, prioritet=None):
    """Sørger for at sedlerne i en fil ikke overlapper, og at alle sider hører til en seddel.
    Sedlen `prioritet` (den man lige har rettet) vinder ved overlap."""
    ejer = [None] * (n_sider + 1)             # side -> post
    rækkefølge = sorted(poster, key=lambda p: (p is prioritet, p["side"]))
    for p in rækkefølge:                       # prioritet tegnes sidst og vinder
        for s_ in range(p["side"], min(n_sider, p["side"] + p["sider"] - 1) + 1):
            ejer[s_] = p
    ud, forrige = [], None
    for s_ in range(1, n_sider + 1):
        p = ejer[s_]
        if p is None:                          # side uden seddel -> ny seddel man kan rette
            base = forrige or {}
            p = {"lev": "", "dato": base.get("dato", ""), "sag": base.get("sag", ""), "tekst": "",
                 "kilde": base.get("kilde", ""), "ny": True}
            ejer[s_] = p
        if forrige is not None and ud and ud[-1]["_ref"] is p and ud[-1]["side"] + ud[-1]["sider"] == s_:
            ud[-1]["sider"] += 1
        else:
            ny = {k: v for k, v in p.items() if k not in ("side", "sider", "ny", "_ref")}
            ny.update(side=s_, sider=1, _ref=p)
            ud.append(ny)
        forrige = p
    for p in ud:
        p.pop("_ref", None)
    return ud


class RetSeddel(tk.Toplevel):
    def __init__(self, soeg, rel, post):
        super().__init__(soeg)
        self.soeg, self.rel, self.post = soeg, rel, post
        self.rod = soeg.rod
        F = FARVE
        self.configure(bg=F["panel"])
        self.title("Ret følgeseddel")
        self.resizable(False, False)
        self.transient(soeg)
        self.grab_set()
        self.n_sider = antal_sider(os.path.join(self.rod, rel))
        ramme = ttk.Frame(self, style="Panel.TFrame", padding=(22, 18))
        ramme.pack(fill="both", expand=True)
        ttk.Label(ramme, text=rel, style="PanelDaempet.TLabel").grid(row=0, column=0, columnspan=4, sticky="w",
                                                                     pady=(0, 10))

        def felt(raekke, tekst, var, bredde=26, kol=0, vaerdier=None):
            ttk.Label(ramme, text=tekst, style="Panel.TLabel", font=(SKRIFT, 10, "bold")).grid(
                row=raekke, column=kol, sticky="w", pady=6, padx=(0, 10))
            if vaerdier is not None:
                w = ttk.Combobox(ramme, textvariable=var, width=bredde, values=vaerdier, font=(SKRIFT, 11))
            else:
                w = ttk.Entry(ramme, textvariable=var, width=bredde, font=(SKRIFT, 11))
            w.grid(row=raekke, column=kol + 1, sticky="w", pady=6)
            return w

        kendte = sorted({l["navn"] for l in soeg.app.ind.get("leverandoerer", [])} |
                        {p.get("lev") for _, p in soeg.poster() if p.get("lev")}, key=str.lower)
        self.lev = tk.StringVar(value=post.get("lev", ""))
        self.dato = tk.StringVar(value=post.get("dato", ""))
        self.sag = tk.StringVar(value=post.get("sag", ""))
        self.side = tk.IntVar(value=post["side"])
        self.sider = tk.IntVar(value=post.get("sider", 1))
        foerste = felt(1, "Leverandør", self.lev, 28, vaerdier=kendte)
        felt(2, "Dato (dd-mm-åååå)", self.dato, 14)
        felt(3, "Sagsnummer", self.sag, 14)
        ttk.Label(ramme, text="Sider", style="Panel.TLabel", font=(SKRIFT, 10, "bold")).grid(
            row=4, column=0, sticky="w", pady=6)
        sf = ttk.Frame(ramme, style="Panel.TFrame")
        sf.grid(row=4, column=1, sticky="w")
        ttk.Label(sf, text="fra side", style="Panel.TLabel").pack(side="left")
        ttk.Spinbox(sf, from_=1, to=self.n_sider, textvariable=self.side, width=4,
                    command=self.opdater).pack(side="left", padx=6)
        ttk.Label(sf, text="antal sider", style="Panel.TLabel").pack(side="left", padx=(8, 0))
        ttk.Spinbox(sf, from_=1, to=self.n_sider, textvariable=self.sider, width=4,
                    command=self.opdater).pack(side="left", padx=6)
        ttk.Label(sf, text=f"(filen har {self.n_sider} side{'r' if self.n_sider != 1 else ''})",
                  style="PanelDaempet.TLabel").pack(side="left", padx=6)

        self.info = tk.Label(ramme, text="", bg=F["billedbg"], fg=F["tekst"], font=(SKRIFT, 9), justify="left",
                             anchor="w", wraplength=460, padx=10, pady=8)
        self.info.grid(row=5, column=0, columnspan=4, sticky="we", pady=(12, 4))
        knapper = ttk.Frame(ramme, style="Panel.TFrame")
        knapper.grid(row=6, column=0, columnspan=4, sticky="e", pady=(12, 0))
        ttk.Button(knapper, text="Annullér", command=self.destroy).pack(side="right")
        ttk.Button(knapper, text="Gem", style="Blaa.TButton", command=self.gem).pack(side="right", padx=8)
        for v in (self.lev, self.dato, self.sag, self.side, self.sider):
            v.trace_add("write", lambda *a: self.opdater())
        self.bind("<Return>", lambda e: self.gem())
        self.bind("<Escape>", lambda e: self.destroy())
        self.opdater()
        foerste.focus_set()

    def tal(self, var, std):
        try:
            return int(var.get())
        except (tk.TclError, ValueError):
            return std

    def nyt_maal(self):
        """Den fil sedlen skal ligge i efter rettelsen (None = bliv hvor den er).
        Sedlen flyttes kun, når man selv ændrer sag eller dato."""
        dato = laes_dato_felt(self.dato.get())
        if not dato:
            return None
        lev, sag = self.lev.get().strip(), self.sag.get().strip()
        kilde = os.path.join(self.rod, self.rel)
        aendret = sag != self.post.get("sag", "") or dato.strftime("%d-%m-%Y") != self.post.get("dato", "")
        if aendret:
            mappe, navn = foelgeseddel_sti(self.rod, lev, dato, sag, ".pdf")
            maal = os.path.join(mappe, navn)
        elif not sag and lev != self.post.get("lev", "") and self.n_sider == self.post.get("sider", 1):
            # enkeltstående seddel uden sag: ret filnavnet til den nye leverandør
            maal = os.path.join(os.path.dirname(kilde), f"{sikkert_navn(lev)} {dato.strftime('%d-%m-%Y')}.pdf")
        else:
            return None
        if os.path.normcase(os.path.abspath(maal)) == os.path.normcase(os.path.abspath(kilde)):
            return None
        return maal

    def opdater(self):
        tekst = []
        if not laes_dato_felt(self.dato.get()):
            tekst.append("Skriv datoen som dd-mm-åååå.")
        else:
            maal = self.nyt_maal()
            if maal:
                tekst.append("Sedlens side(r) flyttes til:\n" + rel_sti(self.rod, maal))
            side, sider = self.tal(self.side, 1), self.tal(self.sider, 1)
            if side + sider - 1 > self.n_sider:
                tekst.append(f"Filen har kun {self.n_sider} sider.")
            elif (side, sider) != (self.post["side"], self.post.get("sider", 1)):
                tekst.append(f"Sedlen bliver side {side}" + (f"–{side + sider - 1}" if sider > 1 else "") + ".")
        self.info.config(text="\n".join(tekst) or "Registret og bogmærkerne i PDF'en bliver opdateret.")

    def gem(self):
        lev = self.lev.get().strip()
        dato = laes_dato_felt(self.dato.get())
        side, sider = self.tal(self.side, 0), self.tal(self.sider, 0)
        if not lev or not dato:
            messagebox.showinfo("Mangler", "Skriv leverandør og dato (dd-mm-åååå).", parent=self)
            return
        if side < 1 or sider < 1 or side + sider - 1 > self.n_sider:
            messagebox.showinfo("Sider", f"Siderne skal ligge mellem 1 og {self.n_sider}.", parent=self)
            return
        try:
            self.config(cursor="watch")
            self.update()
            ret_seddel(self.rod, self.soeg.d, self.rel, self.post,
                       dict(self.post, lev=lev, dato=dato.strftime("%d-%m-%Y"), sag=self.sag.get().strip(),
                            side=side, sider=sider), self.nyt_maal())
            gem_indeks(self.rod, self.soeg.d)
        except Exception as e:
            log_fejl(f"Ret seddel: {e}")
            messagebox.showerror("Fejl", f"Rettelsen kunne ikke gemmes:\n{e}", parent=self)
            return
        finally:
            self.config(cursor="")
        # husk leverandøren til næste gang
        levs = self.soeg.app.ind.setdefault("leverandoerer", [])
        l_ = next((l for l in levs if l["navn"].lower() == lev.lower()), None)
        if l_ is None:
            l_ = {"navn": lev, "noegler": [], "cvr": []}
            levs.append(l_)
        gammel = self.post.get("lev", "")
        if gammel and gammel.lower() != lev.lower() and lev.lower() not in self.post.get("tekst", "").lower() \
                and gammel not in l_.setdefault("noegler", []):
            l_["noegler"].append(gammel)
        self.soeg.app.gem()
        self.soeg.vis_resultater()
        self.soeg.status.config(text="✓ Rettelsen er gemt.", foreground="#047857")
        self.destroy()


def ret_seddel(rod, d, rel, gammel, ny, maal):
    """Gemmer rettelsen i registret. Hvis sedlen skal ligge i en anden fil (ny sag/måned),
    flyttes siderne derhen."""
    kilde = os.path.join(rod, rel)
    info = d["filer"][rel]
    poster = info["poster"]
    idx = next(i for i, p in enumerate(poster) if p is gammel)
    n = antal_sider(kilde)
    if maal is None:
        poster[idx] = ny
        registrer_fil(rod, d, kilde, ryd_poster(poster, n, prioritet=ny))
        return
    # --- flyt siderne til en anden fil ---
    sider0 = list(range(ny["side"] - 1, ny["side"] - 1 + ny["sider"]))
    data = pdf_fra_sider(kilde, sider0)
    os.makedirs(os.path.dirname(maal), exist_ok=True)
    if ny.get("sag"):                       # læg ind bagerst i sagens PDF
        tmp = maal + ".ny.pdf"
        with open(tmp, "wb") as f:
            f.write(data)
        start = pdf_sider(maal) + 1 if os.path.exists(maal) else 1
        maal_poster = d["filer"].get(rel_sti(rod, maal), {}).get("poster", [])
        tilfoej_til_pdf(maal, [tmp])
        os.remove(tmp)
    else:                                   # egen fil i 'Uden sagsnummer'
        base, ext = os.path.splitext(maal)
        k = 2
        while os.path.exists(maal):
            maal, k = f"{base} ({k}){ext}", k + 1
        with open(maal, "wb") as f:
            f.write(data)
        start, maal_poster = 1, []
    registrer_fil(rod, d, maal, maal_poster + [dict(ny, side=start)])
    # --- fjern siderne fra den gamle fil ---
    rest = [p for i, p in enumerate(poster) if i != idx]
    if kilde.lower().endswith(".pdf") and n > len(sider0):
        tilbage = fjern_sider(kilde, sider0)
        fra, antal = sider0[0] + 1, len(sider0)
        flyttet = []
        for p in rest:
            if p["side"] > fra:
                p = dict(p, side=p["side"] - antal)
            flyttet.append(p)
        registrer_fil(rod, d, kilde, ryd_poster(flyttet, tilbage))
    else:                                   # hele filen er flyttet -> gammel fil i papirkurven
        d["filer"].pop(rel, None)
        til_papirkurv(kilde)
        ryd_tomme_op(os.path.dirname(kilde), rod)     # tom Sag-mappe, måned og år slettes


# ---------- find sedler der ligner ----------
def seddel_ord(tekst):
    """Ord og 'stempel-tal' (CVR/telefon = 8 cifre) fra en seddel – det der kendetegner leverandøren."""
    t = (tekst or "").lower()
    ud = re.findall(r"[a-zæøåéü]{3,}", t)
    ud += ["#" + n for n in re.findall(r"(?<!\d)(\d{2} ?\d{2} ?\d{2} ?\d{2})(?!\d)", t)]
    return [w.replace(" ", "") for w in ud]


def lignende_sedler(maal_tekst, kandidater, antal=20):
    """kandidater: [(noegle, tekst)]. Returnerer [(score 0-1, noegle)] – mest lig først (TF-IDF + cosinus)."""
    import math
    from collections import Counter
    taelt = [(k, Counter(seddel_ord(t))) for k, t in kandidater]
    df = Counter()
    for _, c in taelt:
        df.update(c.keys())
    n = len(taelt) + 1

    def vektor(c):
        v = {w: (1 + math.log(f)) * math.log(n / (1 + df.get(w, 0))) for w, f in c.items()}
        laengde = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / laengde for w, x in v.items()}
    mv = vektor(Counter(seddel_ord(maal_tekst)))
    if not mv:
        return []
    ud = []
    for k, c in taelt:
        if not c:
            continue
        v = vektor(c)
        score = sum(x * v.get(w, 0.0) for w, x in mv.items())
        if score > 0.02:
            ud.append((score, k))
    ud.sort(key=lambda x: -x[0])
    return ud[:antal]


def lev_noegle(navn):
    """'BAUHAUS', 'Bauhaus ' og 'bauhaus' er den samme leverandør."""
    return " ".join((navn or "").split()).casefold()


def lev_navne(navne, kendte=()):
    """Én pæn stavemåde pr. leverandør: den fra leverandør-listen, ellers den der bruges mest."""
    from collections import Counter
    kendt = {lev_noegle(k.get("navn") if isinstance(k, dict) else k): (k.get("navn") if isinstance(k, dict) else k)
             for k in kendte}
    taelt = {}
    for n in navne:
        n = " ".join((n or "").split())
        if n:
            taelt.setdefault(lev_noegle(n), Counter())[n] += 1
    ud = {}
    for noegle, c in taelt.items():
        ud[noegle] = kendt.get(noegle) or max(c, key=lambda x: (c[x], not x.isupper(), x))
    return ud


def slet_seddel(rod, d, rel, post):
    """Trækker én seddels sider ud af filen og retter registret. De slettede sider gemmes
    som en lille PDF i papirkurven, så det kan fortrydes. Returnerer stien til papirkurv-filen."""
    kilde = os.path.join(rod, rel)
    info = d["filer"][rel]
    poster = info["poster"]
    idx = next(i for i, p in enumerate(poster) if p is post)
    n = antal_sider(kilde)
    sider0 = [i for i in range(post["side"] - 1, post["side"] - 1 + post.get("sider", 1)) if i < n]
    if kilde.lower().endswith(".pdf") and n > len(sider0):
        # gem de slettede sider som en egen PDF ved siden af og læg den i papirkurven
        navn = " ".join(x for x in ("Slettet seddel", post.get("lev") or "", post.get("dato") or "") if x)
        navn = re.sub(r'[\\/:*?"<>|]', "-", navn)
        base = os.path.join(os.path.dirname(kilde), f"{navn} fra {os.path.splitext(os.path.basename(kilde))[0]}")
        kopi, k = base + ".pdf", 2
        while os.path.exists(kopi):
            kopi, k = f"{base} ({k}).pdf", k + 1
        with open(kopi, "wb") as f:
            f.write(pdf_fra_sider(kilde, sider0))
        if not til_papirkurv(kopi):
            os.remove(kopi)
            raise RuntimeError("De slettede sider kunne ikke lægges i papirkurven – intet er slettet.")
        tilbage = fjern_sider(kilde, sider0)
        fra, antal = sider0[0] + 1, len(sider0)
        rest = []
        for i, p in enumerate(poster):
            if i == idx:
                continue
            rest.append(dict(p, side=p["side"] - antal) if p["side"] > fra else p)
        registrer_fil(rod, d, kilde, ryd_poster(rest, tilbage))
        return kopi
    # sedlen er hele filen -> filen i papirkurven
    if not til_papirkurv(kilde):
        raise RuntimeError("Filen kunne ikke lægges i papirkurven – intet er slettet.")
    d["filer"].pop(rel, None)
    ryd_tomme_op(os.path.dirname(kilde), rod)
    return kilde


def reparer_datoer(rod, d, laes_igen=False, fremskridt=None):
    """Udfylder manglende datoer i registret – fra sedlens gemte tekst, fra filnavnet,
    og (laes_igen=True) ved at læse siden igen, hvis der ikke er gemt tekst.
    Returnerer (antal udfyldt, antal der stadig mangler)."""
    udfyldt = mangler = 0
    for rel, info in list(d["filer"].items()):
        poster = info.get("poster", [])
        if all(p.get("dato") for p in poster):
            continue
        sti = os.path.join(rod, rel)
        side_tekst = None
        aendret = False
        for p in poster:
            if p.get("dato"):
                continue
            dato = find_dato(p.get("tekst", ""))
            if not dato and laes_igen and len(p.get("tekst", "").strip()) < 30 and os.path.exists(sti):
                try:
                    if side_tekst is None:
                        if fremskridt:
                            fremskridt(rel)
                        side_tekst = side_tekster(sti)
                    tekst = "\n".join(side_tekst[p["side"] - 1:p["side"] - 1 + p.get("sider", 1)])
                    p["tekst"] = tekst[:6000]
                    dato = find_dato(tekst)
                except Exception as e:
                    log_fejl(f"Læs dato igen {sti}: {e}")
            if not dato:   # fx 'Stark 26-06-2026.pdf' eller originalens navn
                for navn in (os.path.splitext(os.path.basename(rel))[0], os.path.splitext(p.get("kilde", ""))[0]):
                    dato = find_dato(navn.replace("_", " "))
                    if dato:
                        break
            if dato:
                p["dato"] = dato.strftime("%d-%m-%Y")
                udfyldt += 1
                aendret = True
            else:
                mangler += 1
        if aendret and os.path.exists(sti):
            registrer_fil(rod, d, sti, poster)     # også bogmærkerne i PDF'en
    return udfyldt, mangler


# ---------- automatisk opdatering af følgeseddel-registret ----------
REGISTER_LAAS = threading.Lock()      # kun én opdatering af registret ad gangen
AUTO_REGISTER_MS = 15 * 60 * 1000     # hvert kvarter


def filer_i_foelgemappe(rod):
    typer = BILLEDTYPER + DOKUMENTTYPER
    for mappe, mapper, filer in os.walk(rod):
        for n in filer:
            if n.lower().endswith(typer) and not n.endswith(".tmp"):
                yield os.path.join(mappe, n)


def opdater_register_baggrund(rod, levs, ign, cifre, stop=lambda: False):
    """Læser nye/ændrede filer i følgeseddel-mappen ind i registret uden at blokere programmet.
    Den langsomme læsning sker uden at holde registret åbent; til sidst flettes resultatet
    ind i den nyeste udgave af registret. Returnerer (antal nye, antal fjernet, antal i alt)."""
    d = laes_indeks(rod)
    alle = list(filer_i_foelgemappe(rod))
    mangler = []
    for sti in alle:
        post = d["filer"].get(rel_sti(rod, sti))
        try:
            if not post or abs(post["mtime"] - os.stat(sti).st_mtime) > 1:
                mangler.append(sti)
        except OSError:
            pass
    nye = {"filer": {}}
    for sti in mangler:
        if stop():
            break
        try:
            poster = analyser_fil(sti, levs, ign, cifre, sag_fra_mappenavn(sti))
            tmp = {"filer": {}}
            gl = d["filer"].get(rel_sti(rod, sti))
            if gl:
                tmp["filer"][rel_sti(rod, sti)] = gl
            registrer_fil(rod, tmp, sti, poster)
            nye["filer"].update(tmp["filer"])
        except Exception as e:
            log_fejl(f"Auto-register {sti}: {e}")
    # flet ind i det nyeste register (andre vinduer kan have gemt imens)
    d = laes_indeks(rod)
    findes = {rel_sti(rod, s) for s in filer_i_foelgemappe(rod)}
    fjernet = 0
    for r in list(d["filer"]):
        if r not in findes:
            del d["filer"][r]
            fjernet += 1
    for r, info in nye["filer"].items():
        if r in findes:
            d["filer"][r] = info
    try:
        reparer_datoer(rod, d)       # hurtig: datoer ud fra den gemte tekst
    except Exception as e:
        log_fejl(f"Auto-register datoer: {e}")
    if nye["filer"] or fjernet:
        gem_indeks(rod, d)
    return len(nye["filer"]), fjernet, len(d["filer"])


class FoelgeSoeg(tk.Toplevel):
    """Søg i følgesedlerne – også de enkelte sedler inde i en samlet sags-PDF."""

    ANTAL_NYE = 20

    def __init__(self, app, rod, fane="alle"):
        super().__init__(app)
        self.app, self.rod = app, rod
        self.fane = fane
        self.nye_sortering = ("tilf", True)      # egen sortering i fanen 'Sidste nye sedler'
        app.foelge_soeg_vinduer = [v for v in getattr(app, "foelge_soeg_vinduer", []) if v.winfo_exists()] + [self]
        F = FARVE
        self.configure(bg=F["bg"])
        self.title("Søg i følgesedler")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1300, sw - 60)}x{min(860, sh - 90)}")
        self.minsize(900, 560)
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass
        try:
            self.migreret = migrer_sag_mapper(rod)
        except Exception as e:
            self.migreret = 0
            log_fejl(f"Flyt gamle Sag-mapper: {e}")
        self.d = laes_indeks(rod)
        try:   # udfyld manglende datoer ud fra den tekst der allerede er gemt (hurtigt)
            self.udfyldt, _ = reparer_datoer(rod, self.d)
            if self.udfyldt:
                gem_indeks(rod, self.d)
        except Exception as e:
            self.udfyldt = 0
            log_fejl(f"Reparer datoer: {e}")
        self.stop = False

        # faner øverst
        fanebar = tk.Frame(self, bg=F["header"])
        fanebar.pack(fill="x")
        self.fane_knapper = {}
        for noegle, tekst in (("alle", "Alle sedler"), ("nye", f"Sidste nye sedler ({self.ANTAL_NYE})")):
            k = tk.Label(fanebar, text=tekst, font=(SKRIFT, 11, "bold"), padx=18, pady=8, cursor="hand2")
            k.pack(side="left")
            k.bind("<Button-1>", lambda e, n=noegle: self.vaelg_fane(n))
            self.fane_knapper[noegle] = k
        k = tk.Label(fanebar, text="Ligner…", font=(SKRIFT, 11, "bold"), padx=18, pady=8, cursor="hand2")
        k.bind("<Button-1>", lambda e: self.vaelg_fane("lignende"))
        self.fane_knapper["lignende"] = k            # vises først, når man har søgt efter lignende
        self.lignende_maal = None
        self.farv_faner()

        top = ttk.Frame(self, style="Panel.TFrame", padding=(18, 12))
        top.pack(fill="x")
        ttk.Label(top, text="Søg", style="Panel.TLabel", font=(SKRIFT, 11, "bold")).pack(side="left")
        self.soeg = tk.StringVar()
        felt = ttk.Entry(top, textvariable=self.soeg, width=34, font=(SKRIFT, 11))
        felt.pack(side="left", padx=(8, 16))
        ttk.Label(top, text="Leverandør", style="PanelDaempet.TLabel").pack(side="left")
        self.lev = tk.StringVar(value="Alle")
        self.lev_boks = ttk.Combobox(top, textvariable=self.lev, state="readonly", width=18)
        self.lev_boks.pack(side="left", padx=8)
        ttk.Label(top, text="År", style="PanelDaempet.TLabel").pack(side="left", padx=(8, 0))
        self.aar = tk.StringVar(value="Alle")
        self.aar_boks = ttk.Combobox(top, textvariable=self.aar, state="readonly", width=6)
        self.aar_boks.pack(side="left", padx=8)
        ttk.Label(top, text="Måned", style="PanelDaempet.TLabel").pack(side="left")
        self.maaned = tk.StringVar(value="Alle")
        ttk.Combobox(top, textvariable=self.maaned, state="readonly", width=10,
                     values=["Alle"] + [m.lower() for m in MAANEDER]).pack(side="left", padx=8)
        ttk.Button(top, text="Opdatér register", command=self.opdater_register).pack(side="right")
        ttk.Button(top, text="Sortér løse filer", command=self.sorter_loese).pack(side="right", padx=8)
        self.stop_knap = ttk.Button(top, text="Stop", style="Roed.TButton", command=self.stop_nu)
        tk.Frame(self, bg=F["kant"], height=1).pack(fill="x")

        bund = ttk.Frame(self, style="Panel.TFrame", padding=(18, 10))
        bund.pack(side="bottom", fill="x")
        tk.Frame(self, bg=F["kant"], height=1).pack(side="bottom", fill="x")
        self.status = ttk.Label(bund, text="", style="PanelDaempet.TLabel")
        self.status.pack(side="left")
        ttk.Button(bund, text="Luk", command=self.destroy).pack(side="right")
        ttk.Button(bund, text="Vis i mappe", command=self.vis_i_mappe).pack(side="right", padx=6)
        ttk.Button(bund, text="Åbn PDF", style="Blaa.TButton", command=self.aabn).pack(side="right")
        ttk.Button(bund, text="✎  Ret seddel…", style="Lilla.TButton", command=self.ret).pack(side="right", padx=6)

        # forhåndsvisning til højre (med zoom)
        self.visning = ZoomBillede(self)
        self.visning.configure(width=520)
        self.visning.pack_propagate(False)
        self.visning.pack(side="right", fill="both")
        self._vist = None

        ramme = ttk.Frame(self, padding=(12, 10))
        ramme.pack(side="left", fill="both", expand=True)
        self.liste_ramme = ramme
        # originalen ved 'Find sedler der ligner' – vises ved siden af den valgte seddel
        self.original = ZoomBillede(self)
        self.original.configure(width=440)
        self.original.pack_propagate(False)
        self._original_vist = None
        kol = ("lig", "tilf", "lev", "dato", "sag", "side", "fil")
        self.liste = ttk.Treeview(ramme, columns=kol, show="headings", selectmode="browse")
        self.overskrifter = {"lig": "Ligner", "tilf": "Kom ind", "lev": "Leverandør", "dato": "Dato", "sag": "Sag",
                             "side": "Side", "fil": "Fil"}
        self.sortering = (app.ind.get("soeg_sortering", "dato"), app.ind.get("soeg_faldende", True))
        if self.sortering[0] == "tilf":
            self.sortering = ("dato", True)
        for k, b in (("lig", 70), ("tilf", 120), ("lev", 170), ("dato", 95), ("sag", 75), ("side", 60), ("fil", 330)):
            self.liste.heading(k, text=self.overskrifter[k], command=lambda k=k: self.sorter_efter(k))
            self.liste.column(k, width=b, anchor="w", stretch=(k == "fil"))
        stil = ttk.Style(self)
        stil.configure("Treeview", rowheight=26, font=(SKRIFT, 10), background="white", fieldbackground="white")
        stil.configure("Treeview.Heading", font=(SKRIFT, 10, "bold"))
        sb = ttk.Scrollbar(ramme, orient="vertical", command=self.liste.yview)
        self.liste.configure(yscrollcommand=sb.set)
        self.liste.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.liste.bind("<<TreeviewSelect>>", lambda e: self.vis_side())
        self.liste.bind("<Double-1>", lambda e: self.ret())
        self.liste.bind("<F2>", lambda e: self.ret())
        self.liste.bind("<Button-3>", self.hoejreklik)
        self.liste.bind("<Delete>", lambda e: self.slet())

        self.soeg.trace_add("write", lambda *a: self.vis_resultater())
        for w in top.winfo_children():
            if isinstance(w, ttk.Combobox):
                w.bind("<<ComboboxSelected>>", lambda e: self.vis_resultater())
        self.transient(app)
        felt.focus_set()
        self.vis_resultater()
        mangler = self.filer_der_mangler()
        loese = self.loese_filer()
        if self.udfyldt:
            self.status.config(text=f"✓ {self.udfyldt} manglende dato(er) er udfyldt ud fra sedlernes tekst.",
                               foreground="#047857")
        if self.migreret:
            self.status.config(text=f"✓ {self.migreret} sags-PDF('er) er flyttet op i måneden – "
                                    f"de tomme 'Sag'-mapper er slettet.", foreground="#047857")
        if loese and not mangler:
            self.status.config(text=f"{len(loese)} løs(e) fil(er) med sagsnummer ligger løst – "
                                    f"tryk 'Sortér løse filer'.", foreground="#b45309")
        if mangler:
            self.status.config(text=f"{len(mangler)} fil(er) i mappen er ikke i registret endnu – "
                                    f"tryk 'Opdatér register' for at kunne søge i dem.", foreground="#b45309")

    # --- register ---
    def alle_filer(self):
        typer = BILLEDTYPER + DOKUMENTTYPER
        for mappe, mapper, filer in os.walk(self.rod):
            for n in filer:
                if n.lower().endswith(typer) and not n.endswith(".tmp"):
                    yield os.path.join(mappe, n)

    def filer_der_mangler(self):
        ud = []
        for sti in self.alle_filer():
            post = self.d["filer"].get(rel_sti(self.rod, sti))
            try:
                if not post or abs(post["mtime"] - os.stat(sti).st_mtime) > 1:
                    ud.append(sti)
            except OSError:
                pass
        return ud

    def stop_nu(self):
        self.stop = True

    # --- løse filer (ikke lagt ind i en sags-PDF) ---
    def loese_filer(self):
        """[(fil, sagsnummer, mål-PDF)] for filer der ligger løst, men har et sagsnummer."""
        cifre = int(self.app.ind.get("sag_cifre", 5))
        maaneder = [m.lower() for m in MAANEDER]
        ud = []
        for sti in self.alle_filer():
            forael = os.path.basename(os.path.dirname(sti))
            if re.fullmatch(r"(?i)sag \w+", forael) or forael.lower() == "uden sagsnummer":
                continue
            if forael.lower() in maaneder and re.match(r"(?i)sag \w+", os.path.basename(sti)):
                continue                                   # sagens PDF – ligger hvor den skal
            m = re.search(r"(?<!\d)(\d{%d})(?!\d)" % cifre, os.path.splitext(os.path.basename(sti))[0])
            sag = m.group(1) if m else ""
            poster = self.d["filer"].get(rel_sti(self.rod, sti), {}).get("poster", [])
            if not sag:
                sager = {p.get("sag") for p in poster if p.get("sag")}
                sag = sager.pop() if len(sager) == 1 else ""
            if not sag:
                continue
            mappe = os.path.dirname(sti)
            if forael.lower() in maaneder and re.fullmatch(r"20\d\d", os.path.basename(os.path.dirname(mappe))):
                maaned_mappe = mappe                       # ligger allerede i År\Måned
            else:
                dato = next((laes_dato_felt(p.get("dato", "")) for p in poster if p.get("dato")), None)
                if not dato:
                    continue
                maaned_mappe = os.path.join(self.rod, str(dato.year), maaneder[dato.month - 1])
            ud.append((sti, sag, os.path.join(maaned_mappe, f"Sag {sag}.pdf")))
        return ud

    def sorter_loese(self):
        loese = self.loese_filer()
        if not loese:
            messagebox.showinfo("Ingen løse filer", "Der er ingen løse filer med sagsnummer – "
                                "alle sedler ligger i deres sags PDF.", parent=self)
            return
        linjer = "\n".join(f"{rel_sti(self.rod, f)}  \u2192  {rel_sti(self.rod, os.path.dirname(m))}"
                           for f, _, m in loese[:15])
        if len(loese) > 15:
            linjer += f"\n… og {len(loese) - 15} mere"
        if not messagebox.askyesno("Sortér løse filer",
                                   f"{len(loese)} fil(er) ligger løst, men har et sagsnummer:\n\n{linjer}\n\n"
                                   "Skal de lægges ind i sagens PDF? (Kommer der en sag-PDF i samme måned, "
                                   "lægges siderne bagerst. Originalerne lægges i papirkurven.)", parent=self):
            return
        levs, ign = self.app.ind.get("leverandoerer", []), self.app.ind.get("lev_ignorer", [])
        cifre = int(self.app.ind.get("sag_cifre", 5))
        ok, fejl = 0, []
        for i, (sti, sag, maal) in enumerate(loese, 1):
            self.status.config(text=f"Sorterer {i} af {len(loese)}: {os.path.basename(sti)} …",
                               foreground=FARVE["daempet"])
            self.config(cursor="watch")
            self.update()
            try:
                poster = self.d["filer"].get(rel_sti(self.rod, sti), {}).get("poster") or \
                    analyser_fil(sti, levs, ign, cifre, sag)
                flyt_ind_i_sag(self.rod, self.d, sti, maal, sag, poster)
                ok += 1
            except Exception as e:
                fejl.append(f"{os.path.basename(sti)}: {e}")
                log_fejl(f"Sortér løs fil {sti}: {e}")
        self.config(cursor="")
        gem_indeks(self.rod, self.d)
        self.vis_resultater()
        self.status.config(text=f"✓ {ok} løs(e) fil(er) lagt ind i deres sag.", foreground="#047857")
        if fejl:
            messagebox.showwarning("Nogle filer kunne ikke flyttes", "\n".join(fejl[:10]), parent=self)

    def opdater_register(self):
        if not REGISTER_LAAS.acquire(blocking=False):
            self.status.config(text="Registret opdateres allerede i baggrunden – listen opdateres selv, "
                                    "når det er færdigt.", foreground=FARVE["daempet"])
            return
        try:
            self.d = laes_indeks(self.rod)        # nyeste udgave (kan være opdateret i baggrunden)
            self._opdater_register()
        finally:
            REGISTER_LAAS.release()

    def genindlaes(self):
        """Kaldes når baggrundsopdateringen har ændret registret."""
        try:
            if not self.winfo_exists():
                return
            self.d = laes_indeks(self.rod)
            self.vis_resultater()
        except Exception as e:
            log_fejl(f"Genindlæs register: {e}")

    def _opdater_register(self):
        mangler = self.filer_der_mangler()
        findes = {rel_sti(self.rod, s) for s in self.alle_filer()}
        for r in list(self.d["filer"]):
            if r not in findes:
                del self.d["filer"][r]
        self.stop = False
        self.stop_knap.pack(side="right", padx=8)
        levs = self.app.ind.get("leverandoerer", [])
        ign = self.app.ind.get("lev_ignorer", [])
        cifre = int(self.app.ind.get("sag_cifre", 5))
        for i, sti in enumerate(mangler, 1):
            if self.stop:
                break
            self.status.config(text=f"Læser {i} af {len(mangler)}: {os.path.basename(sti)} …", foreground=FARVE["daempet"])
            self.config(cursor="watch")
            self.update()
            try:
                poster = analyser_fil(sti, levs, ign, cifre, sag_fra_mappenavn(sti))
                registrer_fil(self.rod, self.d, sti, poster)
            except Exception as e:
                log_fejl(f"Register {sti}: {e}")
            if i % 5 == 0:
                gem_indeks(self.rod, self.d)
        self.config(cursor="")
        self.stop_knap.pack_forget()
        # manglende datoer: læs siderne igen hvis der ikke er gemt tekst
        udfyldt, mangler = reparer_datoer(
            self.rod, self.d, laes_igen=not self.stop,
            fremskridt=lambda rel: (self.status.config(text=f"Leder efter dato i {rel} …"), self.update()))
        self.config(cursor="")
        gem_indeks(self.rod, self.d)
        self.vis_resultater()
        tekst = f"Registret er opdateret ({len(self.d['filer'])} filer)."
        if udfyldt:
            tekst += f"  {udfyldt} manglende dato(er) udfyldt."
        if mangler:
            tekst += f"  {mangler} seddel/sedler mangler stadig dato – vælg dem og tryk 'Ret seddel'."
        self.status.config(text=tekst, foreground="#047857" if not mangler else "#b45309")

    # --- søgning ---
    def poster(self):
        for rel, info in self.d["filer"].items():
            for p in info.get("poster", []):
                yield rel, p

    def farv_faner(self):
        F = FARVE
        for n, k in self.fane_knapper.items():
            if n == self.fane:
                k.config(bg=F["bg"], fg=F["tekst"])
            else:
                k.config(bg=F["header"], fg=F["header_tekst"])

    def vaelg_fane(self, fane):
        if fane == self.fane or (fane == "lignende" and not self.lignende_maal):
            return
        self.fane = fane
        self.farv_faner()
        self.vis_resultater()

    def nyhedsnoegle(self, r):
        """Senest tilføjede først. Gamle sedler uden tidspunkt: filens ændringstid og sidetal."""
        rel, p = r
        try:
            mtime = os.path.getmtime(os.path.join(self.rod, rel))
        except OSError:
            mtime = self.d["filer"].get(rel, {}).get("mtime", 0)
        return (p.get("tilfoejet") or 0, mtime, p.get("side", 0))

    def find_lignende(self):
        v = self.valgt()
        if not v:
            return
        rel, p = v
        if len(seddel_ord(p.get("tekst"))) < 5:
            messagebox.showinfo("Find sedler der ligner", "Der er næsten ingen tekst gemt for denne seddel, "
                                "så den kan ikke sammenlignes. Prøv 'Opdatér register'.", parent=self)
            return
        self.lignende_maal = (rel, p.get("side"), p.get("tekst", ""),
                              " ".join(x for x in (p.get("lev") or "?", p.get("dato") or "") if x))
        k = self.fane_knapper["lignende"]
        k.config(text=f"Ligner: {self.lignende_maal[3]}  ✕")
        if not k.winfo_ismapped():
            k.pack(side="left")
        k.bind("<Button-1>", self.klik_lignende_fane)
        self.fane = None
        self.vaelg_fane("lignende")

    def klik_lignende_fane(self, e):
        k = e.widget
        if self.fane == "lignende" and e.x > k.winfo_width() - 30:      # klik på ✕ lukker fanen
            k.pack_forget()
            self.lignende_maal = None
            self.fane = None
            self.vaelg_fane("alle")
        else:
            self.vaelg_fane("lignende")

    def vis_lignende(self):
        rel0, side0, tekst0, navn0 = self.lignende_maal
        self.vis_original(True)
        self.liste.configure(displaycolumns=("lig", "lev", "dato", "sag", "side", "fil"))
        for k, t in self.overskrifter.items():
            self.liste.heading(k, text=t + "  \u25bc" if k == "lig" else t)
        kandidater, opslag = [], {}
        for i, (rel, p) in enumerate(self.poster()):
            if rel == rel0 and p.get("side") == side0:
                continue
            kandidater.append((i, p.get("tekst", "")))
            opslag[i] = (rel, p)
        fund = lignende_sedler(tekst0, kandidater, 20)
        self.liste.delete(*self.liste.get_children())
        self.rækker = {}
        self._vist = None
        stemmer = {}
        for i, (score, k) in enumerate(fund):
            rel, p = opslag[k]
            side = str(p["side"]) if p.get("sider", 1) == 1 else f"{p['side']}-{p['side'] + p['sider'] - 1}"
            self.rækker[str(i)] = (rel, p)
            self.liste.insert("", "end", iid=str(i), values=(f"{round(score * 100)} %", "", p.get("lev") or "?",
                                                              p.get("dato") or "?", p.get("sag") or "–", side, rel))
            lev = (p.get("lev") or "").strip()
            if i < 10 and lev and not lev.lower().startswith("ukendt"):
                lev = getattr(self, "lev_pæn", {}).get(lev_noegle(lev), lev)
                stemmer[lev] = stemmer.get(lev, 0) + score
        if not fund:
            self.visning.saet(None, "Ingen sedler ligner")
            self.status.config(text=f"Ingen andre sedler ligner '{navn0}'.", foreground="#b45309")
            return
        self.liste.selection_set("0")
        if stemmer:
            bedst = max(stemmer, key=stemmer.get)
            andel = stemmer[bedst] / sum(stemmer.values())
            sikker = "ret sikkert" if andel > 0.75 and fund[0][0] > 0.35 else "måske"
            self.status.config(text=f"Bedste gæt på leverandør: {bedst} ({sikker}, {round(andel * 100)} % af de 10 "
                                    f"mest lignende).  Brug 'Ret seddel' på din seddel for at sætte leverandøren.",
                               foreground="#047857" if sikker == "ret sikkert" else "#b45309")
        else:
            self.status.config(text="De sedler der ligner, har heller ingen kendt leverandør.", foreground="#b45309")

    def vis_resultater(self):
        if self.fane == "lignende" and self.lignende_maal:
            self.vis_lignende()
            return
        self.vis_original(False)
        self.lev_pæn = lev_navne((p.get("lev") for _, p in self.poster()), self.app.ind.get("leverandoerer", []))
        levs = sorted(self.lev_pæn.values(), key=str.casefold)
        self.lev_boks.config(values=["Alle"] + levs)
        aar = sorted({str(d.year) for d in (self.dato_for(r, p) for r, p in self.poster()) if d}, reverse=True)
        self.aar_boks.config(values=["Alle"] + aar)
        ord_ = [o for o in self.soeg.get().lower().split() if o]
        valgt_lev, valgt_aar, valgt_md = self.lev.get(), self.aar.get(), self.maaned.get()
        rækker = []
        for rel, p in self.poster():
            if valgt_lev != "Alle" and lev_noegle(p.get("lev")) != lev_noegle(valgt_lev):
                continue
            if valgt_aar != "Alle" or valgt_md != "Alle":
                d = self.dato_for(rel, p)
                if not d:
                    continue
                if valgt_aar != "Alle" and str(d.year) != valgt_aar:
                    continue
                if valgt_md != "Alle" and MAANEDER[d.month - 1].lower() != valgt_md:
                    continue
            hø = " ".join((p.get("lev", ""), p.get("dato", ""), p.get("sag", ""), p.get("kilde", ""), rel,
                           p.get("tekst", ""))).lower()
            if all(o in hø for o in ord_):
                rækker.append((rel, p))

        # sedler uden værdi i kolonnen (fx ingen sag) står altid nederst, uanset retning
        kol = self.sortering[0]
        felt = {"lev": "lev", "sag": "sag", "dato": "dato"}.get(kol)
        med = [r for r in rækker if not felt or r[1].get(felt)]
        uden = [r for r in rækker if felt and not r[1].get(felt)]
        med.sort(key=self.sorteringsnoegle, reverse=self.sortering[1])
        uden.sort(key=lambda r: (laes_dato_felt(r[1].get("dato", "")) or datetime.date.min, r[0]), reverse=True)
        rækker = med + uden
        nye = self.fane == "nye"
        if nye:
            rækker = sorted(rækker, key=self.nyhedsnoegle, reverse=True)[:self.ANTAL_NYE]
            nkol, nfald = self.nye_sortering
            if nkol == "tilf":
                rækker.sort(key=self.nyhedsnoegle, reverse=nfald)
            else:
                felt = {"lev": "lev", "sag": "sag", "dato": "dato"}.get(nkol)
                med = [r for r in rækker if not felt or r[1].get(felt)]
                uden = [r for r in rækker if felt and not r[1].get(felt)]
                med.sort(key=lambda r: self.sorteringsnoegle(r, nkol), reverse=nfald)
                uden.sort(key=self.nyhedsnoegle, reverse=True)
                rækker = med + uden
            self.liste.configure(displaycolumns=("tilf", "lev", "dato", "sag", "side", "fil"))
        else:
            self.liste.configure(displaycolumns=("lev", "dato", "sag", "side", "fil"))
        self.vis_pile()
        self.liste.delete(*self.liste.get_children())
        self.rækker = {}
        self._vist = None
        for i, (rel, p) in enumerate(rækker):
            side = str(p["side"]) if p.get("sider", 1) == 1 else f"{p['side']}-{p['side'] + p['sider'] - 1}"
            iid = str(i)
            self.rækker[iid] = (rel, p)
            tilf = p.get("tilfoejet")
            tilf = datetime.datetime.fromtimestamp(tilf).strftime("%d-%m %H:%M") if tilf else ""
            self.liste.insert("", "end", iid=iid, values=("", tilf, self.lev_pæn.get(lev_noegle(p.get("lev")))
                                                          or p.get("lev") or "?", p.get("dato") or "?",
                                                          p.get("sag") or "–", side, rel))
        if nye:
            self.status.config(text=f"De {len(rækker)} sedler der senest er kommet ind i arkivet – nyeste øverst.",
                               foreground=FARVE["daempet"])
        elif not str(self.status.cget("text")).startswith(("Læser", "Registret")) or ord_:
            self.status.config(text=f"{len(rækker)} følgeseddel/-sedler fundet.", foreground=FARVE["daempet"])
        if rækker:
            self.liste.selection_set("0")
        else:
            self.visning.saet(None, "Ingen sedler fundet")

    def sorter_efter(self, kol):
        """Klik på en overskrift: sortér efter den – klik igen for at vende retningen."""
        if self.fane == "lignende":
            return
        if self.fane == "nye":                 # sortér de 20 nyeste – bliv i fanen
            gammel, faldende = self.nye_sortering
            self.nye_sortering = (kol, not faldende) if kol == gammel else (kol, kol in ("dato", "tilf"))
            self.vis_resultater()
            return
        if kol == "tilf":
            return
        gammel, faldende = self.sortering
        self.sortering = (kol, not faldende) if kol == gammel else (kol, kol == "dato")
        self.app.ind["soeg_sortering"], self.app.ind["soeg_faldende"] = self.sortering
        self.app.gem()
        self.vis_resultater()

    def vis_pile(self):
        kol, faldende = self.nye_sortering if self.fane == "nye" else self.sortering
        for k, t in self.overskrifter.items():
            self.liste.heading(k, text=t + ("  \u25bc" if faldende else "  \u25b2") if k == kol else t)

    def sorteringsnoegle(self, r, kol=None):
        rel, p = r
        kol = kol or self.sortering[0]
        dato = laes_dato_felt(p.get("dato", "")) or datetime.date.min

        def tal(t):
            t = str(t or "")
            return (0, int(t), "") if t.isdigit() else (1, 0, t.lower())
        if kol == "lev":
            primaer = ((p.get("lev") or "\uffff").casefold(),)     # sedler uden leverandør sidst
        elif kol == "sag":
            primaer = tal(p.get("sag"))
        elif kol == "side":
            primaer = (p["side"],)
        elif kol == "fil":
            primaer = (rel.casefold(),)
        else:
            primaer = (dato,)
        return primaer + (dato, rel.casefold(), p["side"])

    @staticmethod
    def dato_for(rel, p):
        """Sedlens dato – eller år/måned fra mappen (fx 2026\\april), hvis datoen mangler."""
        d = laes_dato_felt(p.get("dato", ""))
        if d:
            return d
        dele = [x.lower() for x in re.split(r"[\\/]", rel)]
        for i, x in enumerate(dele[:-1]):
            if re.fullmatch(r"20\d\d", x) and dele[i + 1] in [m.lower() for m in MAANEDER]:
                return datetime.date(int(x), [m.lower() for m in MAANEDER].index(dele[i + 1]) + 1, 1)
        return None

    def valgt(self):
        s = self.liste.selection()
        return self.rækker.get(s[0]) if s else None

    def side_billede(self, rel, side_nr):
        sti = os.path.join(self.rod, rel)
        if sti.lower().endswith(".pdf"):
            import pypdfium2 as pdfium
            with open(sti, "rb") as f:
                pdf = pdfium.PdfDocument(f.read())
            side = pdf[min(side_nr, len(pdf)) - 1]
            img = side.render(scale=200 / 72).to_pil().convert("RGB")   # skarp nok til at zoome
            pdf.close()
            return img
        with Image.open(sti) as im:
            img = ImageOps.exif_transpose(im).convert("RGB")
        img.thumbnail((2600, 2600))
        return img

    def vis_original(self, vis):
        """Viser/skjuler originalen ved siden af den valgte seddel."""
        if not vis:
            if self.original.winfo_ismapped():
                self.original.pack_forget()
                self.visning.configure(width=520)
            self._original_vist = None
            return
        if not self.original.winfo_ismapped():
            self.visning.configure(width=440)
            self.original.pack(side="right", fill="both", before=self.liste_ramme)
            sw = self.winfo_screenwidth()           # gør vinduet bredere, så listen ikke bliver klemt
            if self.winfo_width() < min(1700, sw - 60):
                self.geometry(f"{min(1700, sw - 60)}x{self.winfo_height()}")
        rel0, side0, _, navn0 = self.lignende_maal
        if self._original_vist == (rel0, side0):
            return
        self._original_vist = (rel0, side0)
        try:
            img = self.side_billede(rel0, side0)
        except Exception as e:
            self.original.saet(None, f"Originalen kan ikke vises:\n{e}")
            return
        self.original.saet(img, f"ORIGINAL  ·  {navn0}  ·  side {side0}")

    def vis_side(self):
        v = self.valgt()
        if not v:
            self.visning.saet(None, "")
            self._vist = None
            return
        rel, p = v
        if self._vist == (rel, p["side"]):
            return
        self._vist = (rel, p["side"])
        try:
            img = self.side_billede(rel, p["side"])
        except Exception as e:
            self.visning.saet(None, f"Kan ikke vises:\n{e}")
            return
        forklaring = "LIGNER  ·  " if self.fane == "lignende" else ""
        self.visning.saet(img, f"{forklaring}Side {p['side']}  ·  {p.get('lev') or '?'} {p.get('dato') or ''}")

    def ret(self):
        v = self.valgt()
        if not v:
            messagebox.showinfo("Vælg en seddel", "Klik på en seddel i listen først.", parent=self)
            return
        RetSeddel(self, *v)

    def aabn(self):
        v = self.valgt()
        if v:
            self.app.aabn(os.path.join(self.rod, v[0]))

    def vis_i_mappe(self):
        v = self.valgt()
        if v:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(os.path.join(self.rod, v[0]))])

    def hoejreklik(self, e):
        iid = self.liste.identify_row(e.y)
        if not iid:
            return
        self.liste.selection_set(iid)
        self.liste.focus(iid)
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Åbn PDF", command=self.aabn)
        m.add_command(label="✎  Ret seddel…", command=self.ret)
        m.add_command(label="Vis i mappe", command=self.vis_i_mappe)
        m.add_separator()
        m.add_command(label="🔍  Find sedler der ligner…", command=self.find_lignende)
        m.add_separator()
        m.add_command(label="🗑  Slet seddel…", command=self.slet)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def slet(self):
        v = self.valgt()
        if not v:
            return
        rel, p = v
        sti = os.path.join(self.rod, rel)
        n = antal_sider(sti) if os.path.exists(sti) else 0
        sider = p.get("sider", 1)
        hvad = " ".join(x for x in (p.get("lev") or "Ukendt leverandør", p.get("dato") or "") if x)
        sidetekst = f"side {p['side']}" if sider == 1 else f"side {p['side']}-{p['side'] + sider - 1}"
        if n > sider and rel.lower().endswith(".pdf"):
            besked = (f"Slet sedlen '{hvad}'?\n\n{sidetekst} trækkes ud af\n{rel}\n\n"
                      f"Resten af PDF'en ({n - sider} side(r)) bliver liggende. "
                      "De slettede sider lægges i papirkurven, så det kan fortrydes.")
        else:
            besked = (f"Slet sedlen '{hvad}'?\n\nSedlen er hele filen, så filen\n{rel}\n"
                      "lægges i papirkurven.")
        if not messagebox.askyesno("Slet seddel", besked, icon="warning", default="no", parent=self):
            return
        if not REGISTER_LAAS.acquire(blocking=False):
            messagebox.showinfo("Vent lidt", "Registret bliver opdateret i baggrunden lige nu. "
                                "Prøv igen om et øjeblik.", parent=self)
            return
        try:
            self.config(cursor="watch")
            self.update()
            slet_seddel(self.rod, self.d, rel, p)
            gem_indeks(self.rod, self.d)
        except Exception as e:
            log_fejl(f"Slet seddel {rel}: {e}")
            messagebox.showerror("Slet seddel", f"Sedlen kunne ikke slettes:\n{e}", parent=self)
            return
        finally:
            self.config(cursor="")
            REGISTER_LAAS.release()
        self.vis_resultater()
        self.status.config(text=f"✓ Sedlen '{hvad}' er slettet fra {os.path.basename(rel)} "
                                "(ligger i papirkurven).", foreground="#047857")


class Foelgesedler(tk.Toplevel):
    """Gennemgår følgesedler én ad gangen: læser dem, foreslår leverandør/dato/sagsnummer
    og gemmer dem i  Mappe\\År\\måned\\Sag nr\\Leverandør dd-mm-åååå."""

    def __init__(self, app, stier):
        super().__init__(app)
        self.app, self.stier, self.i = app, list(stier), 0
        self.gemt, self.flyttet, self.sprunget = 0, [], 0
        F = FARVE
        self.configure(bg=F["bg"])
        self.title("Sortér følgesedler")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1250, sw - 60)}x{min(860, sh - 90)}")
        self.minsize(900, 600)
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass

        # --- top ---
        top = ttk.Frame(self, style="Panel.TFrame", padding=(18, 12))
        top.pack(fill="x")
        self.overskrift = ttk.Label(top, text="", style="Panel.TLabel", font=(SKRIFT, 14, "bold"))
        self.overskrift.pack(side="left")
        self.filnavn = ttk.Label(top, text="", style="PanelDaempet.TLabel")
        self.filnavn.pack(side="left", padx=14)
        tk.Frame(self, bg=F["kant"], height=1).pack(fill="x")

        # --- bund ---
        bund = ttk.Frame(self, style="Panel.TFrame", padding=(18, 10))
        bund.pack(side="bottom", fill="x")
        tk.Frame(self, bg=F["kant"], height=1).pack(side="bottom", fill="x")
        ttk.Button(bund, text="Stop", command=self.stop).pack(side="left")
        self.gem_knap = ttk.Button(bund, text="Gem og næste  ▸", style="Blaa.TButton", command=self.gem)
        self.gem_knap.pack(side="right")
        ttk.Button(bund, text="Spring over", command=self.spring_over).pack(side="right", padx=8)

        # --- højre: felter ---
        hoejre = ttk.Frame(self, style="Panel.TFrame", padding=(20, 16))
        hoejre.pack(side="right", fill="y")
        tk.Frame(self, bg=F["kant"], width=1).pack(side="right", fill="y")

        def felt_label(tekst):
            ttk.Label(hoejre, text=tekst, style="Panel.TLabel", font=(SKRIFT, 10, "bold")).pack(anchor="w",
                                                                                                pady=(10, 3))

        felt_label("Leverandør")
        self.lev = tk.StringVar()
        self.lev_boks = ttk.Combobox(hoejre, textvariable=self.lev, width=34, font=(SKRIFT, 11))
        self.lev_boks.pack(anchor="w", fill="x")
        self.lev_hint = ttk.Label(hoejre, text="", style="PanelDaempet.TLabel")
        self.lev_hint.pack(anchor="w")

        felt_label("Dato  (dd-mm-åååå)")
        self.dato = tk.StringVar()
        ttk.Entry(hoejre, textvariable=self.dato, width=16, font=(SKRIFT, 11)).pack(anchor="w")
        self.dato_hint = ttk.Label(hoejre, text="", style="PanelDaempet.TLabel")
        self.dato_hint.pack(anchor="w")

        felt_label("Sagsnummer")
        self.sag = tk.StringVar()
        ttk.Entry(hoejre, textvariable=self.sag, width=20, font=(SKRIFT, 11)).pack(anchor="w")
        self.sag_hint = ttk.Label(hoejre, text="", style="PanelDaempet.TLabel")
        self.sag_hint.pack(anchor="w")

        felt_label("Gemmes som")
        self.destination = tk.Label(hoejre, text="", bg=F["billedbg"], fg=F["tekst"], font=(SKRIFT, 9),
                                    justify="left", anchor="w", wraplength=360, padx=10, pady=8)
        self.destination.pack(anchor="w", fill="x")

        valg = ttk.Frame(hoejre, style="Panel.TFrame")
        valg.pack(anchor="w", pady=(12, 0), fill="x")
        stil = ttk.Style(self)
        stil.configure("Panel.TRadiobutton", background=F["panel"], foreground=F["tekst"])
        stil.map("Panel.TRadiobutton", background=[("active", F["panel"])])
        self.flyt = tk.BooleanVar(value=app.ind.get("foelge_flyt", True))
        ttk.Radiobutton(valg, text="Flyt sedlen", value=True, variable=self.flyt,
                        style="Panel.TRadiobutton").pack(side="left")
        ttk.Radiobutton(valg, text="Kopiér sedlen", value=False, variable=self.flyt,
                        style="Panel.TRadiobutton").pack(side="left", padx=14)
        stil.configure("Panel.TCheckbutton", background=F["panel"], foreground=F["tekst"])
        stil.map("Panel.TCheckbutton", background=[("active", F["panel"])])
        self.som_pdf = tk.BooleanVar(value=app.ind.get("foelge_pdf", True))
        ttk.Checkbutton(hoejre, text="Gem billeder som PDF (sedler uden sagsnummer)", variable=self.som_pdf,
                        style="Panel.TCheckbutton", command=self.opdater_destination).pack(anchor="w", pady=(6, 0))
        maal = ttk.Frame(hoejre, style="Panel.TFrame")
        maal.pack(anchor="w", pady=(8, 0), fill="x")
        self.maal_label = ttk.Label(maal, text="", style="PanelDaempet.TLabel", wraplength=280)
        self.maal_label.pack(side="left")
        ttk.Button(maal, text="Skift mappe…", command=self.skift_maal).pack(side="right")

        felt_label("Tekst læst fra sedlen")
        self.tekstfelt = tk.Text(hoejre, height=9, width=44, wrap="word", font=(SKRIFT, 9), relief="flat",
                                 bg=F["billedbg"], fg=F["daempet"], padx=8, pady=6)
        self.tekstfelt.pack(anchor="w", fill="both", expand=True)

        # --- venstre: billede af sedlen (med zoom) ---
        venstre = tk.Frame(self, bg="#17153d")
        venstre.pack(side="left", fill="both", expand=True)
        zl = tk.Frame(venstre, bg="#100e2e")
        zl.pack(fill="x")
        knap = dict(bg="#3d3890", fg="white", activebackground="#4a45a8", activeforeground="white",
                    relief="flat", bd=0, font=(SKRIFT, 11, "bold"), cursor="hand2")
        tk.Button(zl, text="−", width=3, command=lambda: self.zoom_trin(1 / 1.4), **knap).pack(side="left", padx=(10, 2), pady=6)
        tk.Button(zl, text="+", width=3, command=lambda: self.zoom_trin(1.4), **knap).pack(side="left", padx=2, pady=6)
        knap["font"] = (SKRIFT, 9, "bold")
        tk.Button(zl, text="Hele sedlen", command=self.zoom_nulstil, **knap).pack(side="left", padx=(6, 2), pady=6, ipadx=8)
        self.zoom_tekst = tk.Label(zl, text="", bg="#100e2e", fg="#e7e5e4", font=(SKRIFT, 9, "bold"), width=6)
        self.zoom_tekst.pack(side="left", padx=6)
        tk.Label(zl, text="Musehjul = zoom   ·   træk = flyt   ·   dobbeltklik = zoom ind / hele sedlen",
                 bg="#100e2e", fg="#a8a29e", font=(SKRIFT, 9)).pack(side="left", padx=8)
        self.c = tk.Canvas(venstre, bg="#17153d", highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Configure>", lambda e: self.tegn_forhaand())
        self.c.bind("<MouseWheel>", self.hjul)                       # Windows
        self.c.bind("<Button-4>", lambda e: self.hjul(e, 120))       # Linux
        self.c.bind("<Button-5>", lambda e: self.hjul(e, -120))
        self.c.bind("<ButtonPress-1>", self.traek_start)
        self.c.bind("<B1-Motion>", self.traek)
        self.c.bind("<Double-Button-1>", self.dobbeltklik)
        self.forhaand, self.foto = None, None
        self.zoom, self.centrum, self.vis = 1.0, None, (1.0, 0, 0)

        for v in (self.lev, self.dato, self.sag):
            v.trace_add("write", lambda *a: self.opdater_destination())
        self.bind("<Return>", lambda e: self.gem())
        self.bind("<Escape>", lambda e: self.stop())
        self.protocol("WM_DELETE_WINDOW", self.stop)
        self.transient(app)
        self.after(50, self.vis_naeste)

    # --- hjælpere ---
    def leverandoerer(self):
        return self.app.ind.setdefault("leverandoerer", [])

    def opdater_maal_label(self):
        self.maal_label.config(text="Mappe: " + self.app.kort_sti(self.app.ind.get("foelge_mappe", ""), 45))

    def skift_maal(self):
        m = filedialog.askdirectory(parent=self, title="Vælg mappen hvor følgesedlerne skal ligge",
                                    initialdir=self.app.ind.get("foelge_mappe") or os.path.expanduser("~"))
        if m:
            self.app.ind["foelge_mappe"] = os.path.normpath(m)
            self.app.gem()
            self.opdater_maal_label()
            self.opdater_destination()

    def tegn_forhaand(self, hurtig=False):
        self.c.delete("all")
        cw, ch = max(10, self.c.winfo_width()), max(10, self.c.winfo_height())
        if self.forhaand is None:
            self.c.create_text(cw // 2, ch // 2, text="Læser sedlen…", fill="#a8a29e", font=(SKRIFT, 14))
            self.zoom_tekst.config(text="")
            return
        W, H = self.forhaand.size
        tilpas = min((cw - 30) / W, (ch - 30) / H)
        skala = tilpas * self.zoom
        # hvilket punkt i billedet står midt i vinduet (holdt inden for billedet)
        cx, cy = self.centrum or (W / 2, H / 2)
        vw, vh = cw / skala, ch / skala
        cx = W / 2 if vw >= W else min(max(cx, vw / 2), W - vw / 2)
        cy = H / 2 if vh >= H else min(max(cy, vh / 2), H - vh / 2)
        self.centrum = (cx, cy)
        ox, oy = cw / 2 - cx * skala, ch / 2 - cy * skala      # vindues-koordinat for billedets hjørne
        self.vis = (skala, ox, oy)
        # skær kun den synlige del ud og skalér den (hurtigt, også for store iPhone-billeder)
        x0, y0 = max(0, -ox / skala), max(0, -oy / skala)
        x1, y1 = min(W, (cw - ox) / skala), min(H, (ch - oy) / skala)
        if x1 <= x0 or y1 <= y0:
            return
        udsnit = self.forhaand.crop((int(x0), int(y0), int(x1 + 1), int(y1 + 1)))
        stoerrelse = (max(1, int(udsnit.width * skala)), max(1, int(udsnit.height * skala)))
        udsnit = udsnit.resize(stoerrelse, Image.BILINEAR if hurtig else Image.LANCZOS)
        self.foto = ImageTk.PhotoImage(udsnit)
        self.c.create_image(ox + int(x0) * skala, oy + int(y0) * skala, image=self.foto, anchor="nw")
        self.zoom_tekst.config(text=f"{round(self.zoom * 100)}%")
        self.c.config(cursor="fleur" if self.zoom > 1.001 else "")
        if hurtig:   # tegn pænt, når man holder op med at flytte/zoome
            if getattr(self, "_paen", None):
                self.after_cancel(self._paen)
            self._paen = self.after(180, self.tegn_forhaand)

    def zoom_til(self, ny, x=None, y=None):
        """Zoom så punktet under (x, y) i vinduet bliver stående."""
        if self.forhaand is None:
            return
        ny = min(max(ny, 1.0), 12.0)
        skala, ox, oy = self.vis
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        if x is None:
            x, y = cw / 2, ch / 2
        px, py = (x - ox) / skala, (y - oy) / skala               # punktet i billedet
        ny_skala = skala / self.zoom * ny
        self.zoom = ny
        self.centrum = (px - (x - cw / 2) / ny_skala, py - (y - ch / 2) / ny_skala)
        self.tegn_forhaand(hurtig=True)

    def zoom_trin(self, faktor):
        self.zoom_til(self.zoom * faktor)

    def zoom_nulstil(self):
        self.zoom, self.centrum = 1.0, None
        self.tegn_forhaand()

    def hjul(self, e, delta=None):
        delta = e.delta if delta is None else delta
        self.zoom_til(self.zoom * (1.25 if delta > 0 else 1 / 1.25), e.x, e.y)
        return "break"   # rul ikke billedoversigten bag vinduet

    def traek_start(self, e):
        self._traek = (e.x, e.y)

    def traek(self, e):
        if self.forhaand is None or self.zoom <= 1.001 or not getattr(self, "_traek", None):
            return
        skala = self.vis[0]
        dx, dy = e.x - self._traek[0], e.y - self._traek[1]
        self._traek = (e.x, e.y)
        cx, cy = self.centrum
        self.centrum = (cx - dx / skala, cy - dy / skala)
        self.tegn_forhaand(hurtig=True)

    def dobbeltklik(self, e):
        if self.zoom > 1.001:
            self.zoom_nulstil()
        else:
            self.zoom_til(2.5, e.x, e.y)

    def opdater_destination(self):
        dato = laes_dato_felt(self.dato.get())
        rod = self.app.ind.get("foelge_mappe", "")
        if not self.lev.get().strip():
            self.destination.config(text="Skriv leverandøren", fg="#b45309")
        elif not dato:
            self.destination.config(text="Skriv datoen som dd-mm-åååå", fg="#b45309")
        else:
            ext = self.ny_endelse(self.stier[self.i]) if self.i < len(self.stier) else ""
            sag = self.sag.get().strip()
            mappe, navn = foelgeseddel_sti(rod, self.lev.get().strip(), dato, sag, ext)
            rel = os.path.relpath(mappe, rod) if rod else mappe
            tekst = f"{rel}{os.sep}{navn}"
            if sag:
                samlet = os.path.join(mappe, navn)
                sider = pdf_sider(samlet) if os.path.exists(samlet) else 0
                andre = len(andre_med_sag(mappe, sag, samlet))
                if sider:
                    tekst += f"\nLægges ind som side {sider + 1} i sagens PDF"
                else:
                    tekst += "\nNy PDF for sagen i denne måned"
                if andre:
                    tekst += f"\n+ {andre} anden/andre seddel(er) med samme sagsnummer samles ind"
            self.destination.config(text=tekst, fg=FARVE["tekst"])

    def ny_endelse(self, sti):
        ext = os.path.splitext(sti)[1]
        return ".pdf" if self.som_pdf.get() and ext.lower() != ".pdf" else ext

    # --- gennemgang ---
    def vis_naeste(self):
        if self.i >= len(self.stier):
            return self.faerdig()
        sti = self.stier[self.i]
        self.overskrift.config(text=f"Følgeseddel {self.i + 1} af {len(self.stier)}")
        self.filnavn.config(text=os.path.basename(sti))
        self.opdater_maal_label()
        self.forhaand = None
        self.zoom, self.centrum = 1.0, None
        self.tegn_forhaand()
        for v in (self.lev, self.dato, self.sag):
            v.set("")
        self.tekstfelt.config(state="normal")
        self.tekstfelt.delete("1.0", "end")
        self.config(cursor="watch")
        self.gem_knap.config(state="disabled")
        self.update()
        try:
            self.tekst, self.forhaand = laes_foelgeseddel(sti)
        except Exception as e:
            self.tekst, self.forhaand = "", None
            self.tekstfelt.insert("end", f"Kunne ikke læse filen: {e}")
        finally:
            self.config(cursor="")
            self.gem_knap.config(state="normal")
        self.tegn_forhaand()
        self.tekstfelt.insert("end", self.tekst.strip() or "(ingen tekst fundet)")
        self.tekstfelt.config(state="disabled")

        lev, kendt = find_leverandoer(self.tekst, self.leverandoerer(), self.app.ind.get("lev_ignorer", []))
        self.gaet = None if kendt else lev
        self.lev_boks.config(values=sorted((l["navn"] for l in self.leverandoerer()), key=str.lower))
        self.lev.set(lev)
        self.lev_hint.config(text="✓ Kendt leverandør" if kendt else
                             ("Gæt – ret hvis det er forkert" if lev else "Ikke fundet – skriv leverandøren"),
                             foreground="#047857" if kendt else "#b45309")
        dato = find_dato(self.tekst)
        if dato:
            self.dato_hint.config(text="✓ Fundet på sedlen", foreground="#047857")
        else:
            try:
                dato = taget_dato(sti).date()
            except Exception:
                dato = datetime.date.today()
            self.dato_hint.config(text="Ikke fundet på sedlen – bruger filens dato", foreground="#b45309")
        self.dato.set(dato.strftime("%d-%m-%Y"))
        sag, sikker = find_sagsnummer(self.tekst, int(self.app.ind.get("sag_cifre", 5)), sti)
        self.sag.set(sag or "")
        if sag and sikker:
            self.sag_hint.config(text="✓ Fundet på sedlen", foreground="#047857")
        elif sag:
            self.sag_hint.config(text="Gæt – tjek at det er rigtigt", foreground="#b45309")
        else:
            self.sag_hint.config(text="Ikke fundet – skriv det, eller lad feltet stå tomt", foreground="#b45309")
        self.opdater_destination()
        self.lev_boks.focus_set()

    def laer(self, navn):
        """Husk leverandøren, så den genkendes automatisk næste gang."""
        levs = self.leverandoerer()
        lev = next((l for l in levs if l["navn"].lower() == navn.lower()), None)
        if lev is None:
            lev = {"navn": navn, "noegler": [], "cvr": []}
            levs.append(lev)
        cvr = find_cvr(self.tekst)
        if cvr and cvr not in lev.setdefault("cvr", []):
            lev["cvr"].append(cvr)
        tekst = self.tekst.lower()
        if self.gaet and self.gaet.lower() != navn.lower():
            if navn.lower() in tekst:
                # leverandørnavnet står på sedlen; gættet var noget andet (fx eget firmanavn)
                if navn.lower() not in self.gaet.lower():
                    ign = self.app.ind.setdefault("lev_ignorer", [])
                    if self.gaet not in ign:
                        ign.append(self.gaet)
            elif self.gaet.lower() not in [k.lower() for k in lev.setdefault("noegler", [])]:
                lev["noegler"].append(self.gaet)   # navnet står anderledes på sedlen

    def gem(self):
        if self.i >= len(self.stier) or str(self.gem_knap.cget("state")) == "disabled":
            return
        sti = self.stier[self.i]
        navn = self.lev.get().strip()
        dato = laes_dato_felt(self.dato.get())
        if not navn:
            messagebox.showinfo("Leverandør mangler", "Skriv hvem leverandøren er.", parent=self)
            return
        if not dato:
            messagebox.showinfo("Dato mangler", "Skriv datoen som dd-mm-åååå, fx 26-10-2026.", parent=self)
            return
        rod = self.app.foelge_maal(parent=self)
        if not rod:
            return
        sag = self.sag.get().strip()
        som_pdf = self.som_pdf.get() and not sti.lower().endswith(".pdf")
        mappe, filnavn = foelgeseddel_sti(rod, navn, dato, sag, self.ny_endelse(sti))
        if sag:
            if not self.gem_i_sag(sti, mappe, filnavn, sag):
                return
            self.efter_gem(navn)
            return
        try:
            os.makedirs(mappe, exist_ok=True)
            dest = os.path.join(mappe, filnavn)
            base, ext = os.path.splitext(dest)
            n = 2
            while os.path.exists(dest):
                dest, n = f"{base} ({n}){ext}", n + 1
            if som_pdf:
                gem_som_pdf(sti, dest)
                if self.flyt.get():
                    # originalbilledet lægges i papirkurven, så det kan hentes igen
                    if til_papirkurv(sti):
                        self.flyttet.append(sti)
                    else:
                        messagebox.showwarning("Originalen blev ikke fjernet",
                                               "PDF'en er gemt, men originalbilledet kunne ikke lægges i "
                                               "papirkurven. Det ligger stadig, hvor det lå.", parent=self)
            elif self.flyt.get():
                shutil.move(sti, dest)
                self.flyttet.append(sti)
            else:
                shutil.copy2(sti, dest)
        except Exception as e:
            messagebox.showerror("Fejl", f"Sedlen kunne ikke gemmes:\n{e}", parent=self)
            return
        try:
            d = laes_indeks(rod)
            registrer_fil(rod, d, dest, [self.post(1, antal_sider(dest), navn, dato, "", sti)])
            gem_indeks(rod, d)
        except Exception as e:
            log_fejl(f"Register: {e}")
        self.efter_gem(navn)

    def post(self, side, sider, lev, dato, sag, kilde):
        return {"side": side, "sider": sider, "lev": lev, "dato": dato.strftime("%d-%m-%Y"),
                "sag": sag, "tekst": (self.tekst or "")[:6000], "kilde": os.path.basename(kilde)}

    def gem_i_sag(self, sti, mappe, filnavn, sag):
        """Lægger sedlen ind i sagens samlede PDF for måneden – sammen med andre sedler
        med samme sagsnummer, der allerede ligger i måneden."""
        samlet = os.path.join(mappe, filnavn)
        rod = self.app.ind.get("foelge_mappe", "")
        try:
            os.makedirs(mappe, exist_ok=True)
            andre = [a for a in andre_med_sag(mappe, sag, samlet)
                     if os.path.normcase(a) != os.path.normcase(sti)]
            # --- hvad ligger hvor i den samlede PDF (til søgning og bogmærker) ---
            self.config(cursor="watch")
            self.update()
            d = laes_indeks(rod)
            levs, ign = self.leverandoerer(), self.app.ind.get("lev_ignorer", [])
            cifre = int(self.app.ind.get("sag_cifre", 5))
            poster, side = [], 1
            if os.path.exists(samlet):
                kendt = d["filer"].get(rel_sti(rod, samlet), {}).get("poster")
                poster = kendt or analyser_fil(samlet, levs, ign, cifre, sag)
                side = pdf_sider(samlet) + 1
            for a in andre:
                ap = d["filer"].get(rel_sti(rod, a), {}).get("poster") or analyser_fil(a, levs, ign, cifre, sag)
                for p_ in ap:
                    p_ = dict(p_, side=p_["side"] + side - 1, sag=sag)
                    poster.append(p_)
                side += antal_sider(a)
            poster.append(self.post(side, antal_sider(sti), self.lev.get().strip(),
                                    laes_dato_felt(self.dato.get()), sag, sti))
            tilfoej_til_pdf(samlet, andre + [sti])
            for a in andre:
                d["filer"].pop(rel_sti(rod, a), None)
            registrer_fil(rod, d, samlet, poster)
            gem_indeks(rod, d)
        except Exception as e:
            messagebox.showerror("Fejl", f"Sedlen kunne ikke lægges ind i sagens PDF:\n{e}", parent=self)
            return False
        finally:
            self.config(cursor="")
        # de gamle enkelt-sedler ligger nu i den samlede PDF -> i papirkurven med dem
        for a in andre:
            try:
                til_papirkurv(a)
            except Exception:
                pass
        if self.flyt.get():
            try:
                ok = til_papirkurv(sti)
            except Exception:
                ok = False
            if ok:
                self.flyttet.append(sti)
            else:
                messagebox.showwarning("Originalen blev ikke fjernet",
                                       "Sedlen er lagt ind i sagens PDF, men originalen kunne ikke lægges i "
                                       "papirkurven. Den ligger stadig, hvor den lå.", parent=self)
        return True

    def efter_gem(self, navn):
        self.laer(navn)
        self.app.ind["foelge_flyt"] = bool(self.flyt.get())
        self.app.ind["foelge_pdf"] = bool(self.som_pdf.get())
        self.app.gem()
        self.gemt += 1
        self.i += 1
        self.vis_naeste()

    def spring_over(self):
        self.sprunget += 1
        self.i += 1
        self.vis_naeste()

    def stop(self):
        self.faerdig(stoppet=self.i < len(self.stier))

    def faerdig(self, stoppet=False):
        tomme = 0
        if self.flyttet:
            self.app.fjern_fra_visning(self.flyttet)
            tomme = self.app.ryd_tomme_mapper(self.flyttet)
        tekst = f"{self.gemt} følgeseddel/-sedler gemt" + (f", {tomme} tom(me) mappe(r) slettet" if tomme else "")
        if self.sprunget:
            tekst += f", {self.sprunget} sprunget over"
        self.app.status.config(text=tekst + ".")
        if self.gemt and not stoppet:
            if messagebox.askyesno("Færdig", tekst + ".\n\nVil du åbne mappen med følgesedler?", parent=self):
                subprocess.Popen(["explorer", os.path.normpath(self.app.ind.get("foelge_mappe", ""))])
        self.destroy()


def afstand_m(a, b):
    """Afstand i meter mellem to (bredde, længde)."""
    import math
    dy = (a[0] - b[0]) * 111_320
    dx = (a[1] - b[1]) * 111_320 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def grupper_steder(stier_gps, radius=150):
    """Samler billeder taget tæt på hinanden (inden for ~150 m = samme byggeplads) i grupper.
    stier_gps: [(sti, gps)]. Returnerer [(midter-gps, [stier])] – flest billeder først."""
    grupper = []                          # [ [sum_lat, sum_lon, [stier], [gps]] ]
    for sti, g in stier_gps:
        for gr in grupper:
            midt = (gr[0] / len(gr[2]), gr[1] / len(gr[2]))
            if afstand_m(midt, g) <= radius:
                gr[0] += g[0]
                gr[1] += g[1]
                gr[2].append(sti)
                gr[3].append(g)
                break
        else:
            grupper.append([g[0], g[1], [sti], [g]])
    ud = []
    for gr in grupper:
        midt = (gr[0] / len(gr[2]), gr[1] / len(gr[2]))
        rep_ = min(gr[3], key=lambda g: afstand_m(g, midt))      # det billede der ligger mest i midten
        ud.append((rep_, gr[2]))
    ud.sort(key=lambda x: -len(x[1]))
    return ud


def stednavn_til_mappe(adresse):
    """'Hvileholmsvej 13, 5550 Langeskov' -> 'Hvileholmsvej 13, Langeskov' (gyldigt som mappenavn)."""
    if not adresse:
        return ""
    n = re.sub(r",\s*\d{4}\s+", ", ", adresse)
    n = re.sub(r'[\\/:*?"<>|]', "-", n).strip(" .")
    return n


class NavneVindue(tk.Toplevel):
    """Spørger om et nyt navn ved flyt/kopiér – med tidligere brugte navne, der filtreres mens man skriver.
    .svar = navnet, "" (behold navnene) eller None (annullér)."""

    def __init__(self, app, antal, forslag, tidligere, steder=None, kan_slaa_op=True):
        """steder: [(gps, [stier])] fra grupper_steder – billeder med GPS samlet pr. sted.
        Efter lukning: .svar (navn) og .kunde (kundemappe, fx 'Civica', eller '')."""
        super().__init__(app)
        F = FARVE
        self.svar = None
        self.kunde = ""
        self.sted_kunde = app.ind.get("sted_kunde", {})       # navn/sted -> kunde (huskes)
        self.tidligere = tidligere
        self.app = app
        self.steder = steder or []
        self.stednavne = [None] * len(self.steder)
        self.antal = antal
        self.title("Nyt navn?")
        self.configure(bg=F["panel"])
        self.resizable(False, False)
        self.transient(app)
        r = ttk.Frame(self, style="Panel.TFrame", padding=(22, 18))
        r.pack(fill="both", expand=True)
        ttk.Label(r, text=f"Skal de {antal} billede(r) have et nyt navn?", style="Panel.TLabel",
                  font=(SKRIFT, 12, "bold")).pack(anchor="w")
        ttk.Label(r, text="Fx  Tagrenovering  \u2192  undermappen 'Tagrenovering' med\n"
                          "Tagrenovering 1, Tagrenovering 2 …", style="PanelDaempet.TLabel",
                  justify="left").pack(anchor="w", pady=(4, 12))
        ttk.Label(r, text="KUNDE / FIRMA  (valgfri – fx Civica)", style="Sektion.TLabel").pack(anchor="w")
        self.kunde_var = tk.StringVar(value="")
        self.kunde_felt = ttk.Combobox(r, textvariable=self.kunde_var, width=40, font=(SKRIFT, 11),
                                       values=app.ind.get("kunder", []))
        self.kunde_felt.pack(anchor="w", fill="x", pady=(2, 10))
        saet_tip(self.kunde_felt, "Skriv eller vælg kunden. Så lægges billederne i\n"
                                  "kunde › sted › årstal › måned – fx Civica › Grævlingeløkken 46C, Odense › 2026 › november.\n"
                                  "Programmet husker hvilken kunde et sted hører til.")
        ttk.Label(r, text="NAVN / STED", style="Sektion.TLabel").pack(anchor="w")
        self.navn = tk.StringVar(value=forslag)
        self.felt = ttk.Entry(r, textvariable=self.navn, width=42, font=(SKRIFT, 11))
        self.felt.pack(anchor="w", fill="x", pady=(2, 0))
        self.sti_lbl = ttk.Label(r, text="", style="PanelDaempet.TLabel")
        self.sti_lbl.pack(anchor="w", pady=(4, 0))
        self.kunde_var.trace_add("write", lambda *a: self.vis_sti())
        self.navn.trace_add("write", lambda *a: self.foreslaa_kunde())

        # --- forslag ud fra hvor billederne er taget (GPS) ---
        self.sted_ramme = ttk.Frame(r, style="Panel.TFrame")
        if self.steder and kan_slaa_op:
            self.sted_ramme.pack(anchor="w", fill="x", pady=(10, 0))
            self.byg_stedknapper()
            for i, (gps, _) in enumerate(self.steder[:6]):
                navn = app.steder.kendt(gps)
                if navn:
                    self.stednavne[i] = stednavn_til_mappe(navn)
                else:
                    app.steder.slaa_op(gps, lambda n, i=i: self.after(0, self.sted_fundet, i, n))
            self.byg_stedknapper()
        elif self.steder:
            ttk.Label(r, text="Billederne har GPS. Slå 'Vis stednavne fra GPS' til under Mapper,\n"
                              "så foreslås stedet som navn.", style="PanelDaempet.TLabel",
                      justify="left").pack(anchor="w", pady=(8, 0))

        self.overskrift = ttk.Label(r, text="Tidligere brugte navne", style="PanelDaempet.TLabel")
        self.overskrift.pack(anchor="w", pady=(12, 4))
        ramme = tk.Frame(r, bg=F["panel"])
        ramme.pack(fill="both", expand=True)
        self.lb = tk.Listbox(ramme, height=8, font=(SKRIFT, 10), activestyle="none", exportselection=False)
        sb = ttk.Scrollbar(ramme, orient="vertical", command=self.lb.yview)
        self.lb.configure(yscrollcommand=sb.set)
        self.lb.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        knapper = ttk.Frame(r, style="Panel.TFrame")
        knapper.pack(fill="x", pady=(14, 0))
        ttk.Button(knapper, text="Annullér", command=self.annuller).pack(side="right")
        ttk.Button(knapper, text="Behold navnene", command=self.behold).pack(side="right", padx=8)
        ttk.Button(knapper, text="OK", style="Blaa.TButton", command=self.ok).pack(side="right")

        self.navn.trace_add("write", lambda *a: self.filtrer())
        self.lb.bind("<<ListboxSelect>>", self.valgt)
        self.lb.bind("<Double-Button-1>", lambda e: self.ok())
        self.felt.bind("<Down>", lambda e: self.ned())
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.annuller())
        self.protocol("WM_DELETE_WINDOW", self.annuller)
        self._vaelger = False
        self._kunde_auto = True
        self.kunde_felt.bind("<KeyRelease>", lambda e: setattr(self, "_kunde_auto", False))
        self.kunde_felt.bind("<<ComboboxSelected>>", lambda e: setattr(self, "_kunde_auto", False))
        self.foreslaa_kunde()
        self.filtrer(alle=True)
        self.felt.focus_set()
        self.felt.select_range(0, "end")
        self.grab_set()
        self.wait_window(self)

    # --- stedforslag ---
    def sted_fundet(self, i, navn):
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        self.stednavne[i] = stednavn_til_mappe(navn) if navn else ""
        self.byg_stedknapper()

    def byg_stedknapper(self):
        for w in self.sted_ramme.winfo_children():
            w.destroy()
        vis = self.steder[:6]
        med_gps = sum(len(st) for _, st in self.steder)
        if len(self.steder) == 1:
            titel = "Taget her – klik for at bruge stedet som navn:"
        else:
            titel = f"Billederne er taget {len(self.steder)} forskellige steder – klik for at bruge et af dem:"
        ttk.Label(self.sted_ramme, text=titel, style="PanelDaempet.TLabel").pack(anchor="w", pady=(0, 4))
        raekke = ttk.Frame(self.sted_ramme, style="Panel.TFrame")
        raekke.pack(anchor="w", fill="x")
        for i, (gps, stier) in enumerate(vis):
            navn = self.stednavne[i]
            if navn is None:
                tekst, tilstand = "Finder stedet …", "disabled"
            elif not navn:
                tekst, tilstand = f"Ukendt sted", "disabled"
            else:
                tekst, tilstand = navn, "normal"
            if len(self.steder) > 1:
                tekst += f"  ({len(stier)})"
            k = ttk.Button(raekke, text="\u25c9  " + tekst, style="Groen.TButton", state=tilstand,
                           command=lambda n=navn: self.brug_sted(n))
            k.pack(anchor="w", pady=2)
            saet_tip(k, f"Brug '{navn}' som navn for alle {self.antal} billeder" if navn else
                     "Stedet kunne ikke slås op")
        if len(self.steder) > 1:
            klar = [n for n in self.stednavne[:len(vis)] if n]
            uden = self.antal - med_gps
            del_k = ttk.Button(self.sted_ramme, text=f"Del op efter sted  \u2192  {len(klar)} mapper",
                               style="Blaa.TButton", state="normal" if klar else "disabled",
                               command=self.del_efter_sted)
            del_k.pack(anchor="w", pady=(8, 0))
            forklar = "Hvert sted får sin egen mappe og sine egne numre (1, 2, 3 …)."
            if uden > 0 or len(self.steder) > len(vis) or len(klar) < len(vis):
                forklar += "\nBilleder uden kendt sted får navnet i feltet ovenfor (eller beholder deres navn)."
            saet_tip(del_k, forklar)
            ttk.Label(self.sted_ramme, text=forklar, style="PanelDaempet.TLabel", justify="left").pack(
                anchor="w", pady=(4, 0))
        tilpas_hjoerner(self)

    def brug_sted(self, navn):
        if navn:
            self._vaelger = True
            self.navn.set(navn)
            self._vaelger = False
            self.filtrer()
            self.felt.focus_set()
            self.felt.icursor("end")

    def del_efter_sted(self):
        pr_fil = {}
        for i, (_, stier) in enumerate(self.steder):
            navn = self.stednavne[i] if i < len(self.stednavne) else None
            for sti in stier:
                pr_fil[sti] = navn or None
        self.svar = ("pr_sted", pr_fil, self.navn.get())
        self.kunde = self.kunde_var.get().strip()
        self.destroy()

    def filtrer(self, alle=False):
        if self._vaelger:
            return
        tekst = self.navn.get().strip().lower()
        ord_ = tekst.split()
        if alle or not ord_:
            vis = self.tidligere
        else:
            vis = [n for n in self.tidligere if all(o in n.lower() for o in ord_)]
            # navne der begynder med det skrevne først
            vis.sort(key=lambda n: (not n.lower().startswith(tekst),))
        self.lb.delete(0, "end")
        for n in vis[:200]:
            self.lb.insert("end", n)
        if not self.tidligere:
            self.overskrift.config(text="Ingen tidligere navne endnu")
        elif not vis:
            self.overskrift.config(text="Ingen tidligere navne passer – der laves en ny mappe")
        else:
            self.overskrift.config(text=f"Tidligere brugte navne ({len(vis)})")

    def valgt(self, e=None):
        s = self.lb.curselection()
        if s:
            self._vaelger = True
            self.navn.set(self.lb.get(s[0]))
            self._vaelger = False

    def ned(self):
        if self.lb.size():
            self.lb.focus_set()
            self.lb.selection_clear(0, "end")
            self.lb.selection_set(0)
            self.valgt()

    # --- kunde ---
    def foreslaa_kunde(self):
        """Husker programmet hvilken kunde navnet/stedet hører til, udfyldes kunden af sig selv."""
        if not getattr(self, "_kunde_auto", True):
            self.vis_sti()
            return
        k = self.sted_kunde.get(self.navn.get().strip().lower())
        if k is not None and hasattr(self, "kunde_var"):
            self.kunde_var.set(k)
        self.vis_sti()

    def vis_sti(self):
        if not hasattr(self, "sti_lbl"):
            return
        k, n = self.kunde_var.get().strip(), self.navn.get().strip()
        dele = ([k] + ([n] if n else []) + ["årstal", "måned"]) if k else (["årstal", "måned"] + ([n] if n else []))
        self.sti_lbl.config(text="Lægges i:  " + "  ›  ".join(dele) + ("  ›  1, 2, 3 …" if n else ""))

    def ok(self):
        self.svar = self.navn.get()
        self.kunde = self.kunde_var.get().strip()
        self.destroy()

    def behold(self):
        self.svar = ""
        self.kunde = self.kunde_var.get().strip()
        self.destroy()

    def annuller(self):
        self.svar = None
        self.destroy()


STEDER_CACHE = os.path.join(KONFIG_MAPPE, "steder_cache.json")

# Danske postnumre -> postby (fx 5550 Langeskov). OpenStreetMap giver ofte kommunens navn
# (Kerteminde) i stedet for byen, så for danske adresser bruges postbyen ud fra postnummeret.
POSTNR_TEKST = (
    "0910:København C;0929:København C;1001:København K;1002:København K;1003:København K;"
    "1004:København K;1005:København K;1006:København K;1007:København K;1008:København K;"
    "1009:København K;1010:København K;1011:København K;1012:København K;1013:København K;"
    "1014:København K;1015:København K;1016:København K;1017:København K;1018:København K;"
    "1019:København K;1020:København K;1021:København K;1022:København K;1023:København K;"
    "1024:København K;1025:København K;1026:København K;1045:København K;1050:København K;"
    "1051:København K;1052:København K;1053:København K;1054:København K;1055:København K;"
    "1056:København K;1057:København K;1058:København K;1059:København K;1060:København K;"
    "1061:København K;1062:København K;1063:København K;1064:København K;1065:København K;"
    "1066:København K;1067:København K;1068:København K;1069:København K;1070:København K;"
    "1071:København K;1072:København K;1073:København K;1074:København K;1100:København K;"
    "1101:København K;1102:København K;1103:København K;1104:København K;1105:København K;"
    "1106:København K;1107:København K;1110:København K;1111:København K;1112:København K;"
    "1113:København K;1114:København K;1115:København K;1116:København K;1117:København K;"
    "1118:København K;1119:København K;1120:København K;1121:København K;1122:København K;"
    "1123:København K;1124:København K;1125:København K;1126:København K;1127:København K;"
    "1128:København K;1129:København K;1130:København K;1131:København K;1150:København K;"
    "1151:København K;1152:København K;1153:København K;1154:København K;1155:København K;"
    "1156:København K;1157:København K;1158:København K;1159:København K;1160:København K;"
    "1161:København K;1162:København K;1163:København K;1164:København K;1165:København K;"
    "1166:København K;1167:København K;1168:København K;1169:København K;1170:København K;"
    "1171:København K;1172:København K;1173:København K;1174:København K;1175:København K;"
    "1200:København K;1201:København K;1202:København K;1203:København K;1204:København K;"
    "1205:København K;1206:København K;1207:København K;1208:København K;1209:København K;"
    "1210:København K;1211:København K;1212:København K;1213:København K;1214:København K;"
    "1215:København K;1216:København K;1217:København K;1218:København K;1219:København K;"
    "1220:København K;1250:København K;1251:København K;1252:København K;1253:København K;"
    "1254:København K;1255:København K;1256:København K;1257:København K;1258:København K;"
    "1259:København K;1260:København K;1261:København K;1263:København K;1264:København K;"
    "1265:København K;1266:København K;1267:København K;1268:København K;1270:København K;"
    "1271:København K;1300:København K;1301:København K;1302:København K;1303:København K;"
    "1304:København K;1306:København K;1307:København K;1308:København K;1309:København K;"
    "1310:København K;1311:København K;1312:København K;1313:København K;1314:København K;"
    "1315:København K;1316:København K;1317:København K;1318:København K;1319:København K;"
    "1320:København K;1321:København K;1322:København K;1323:København K;1324:København K;"
    "1325:København K;1326:København K;1327:København K;1328:København K;1329:København K;"
    "1350:København K;1352:København K;1353:København K;1354:København K;1355:København K;"
    "1356:København K;1357:København K;1358:København K;1359:København K;1360:København K;"
    "1361:København K;1362:København K;1363:København K;1364:København K;1365:København K;"
    "1366:København K;1367:København K;1368:København K;1369:København K;1370:København K;"
    "1371:København K;1400:København K;1401:København K;1402:København K;1403:København K;"
    "1404:København K;1405:København K;1406:København K;1407:København K;1408:København K;"
    "1409:København K;1410:København K;1411:København K;1412:København K;1413:København K;"
    "1414:København K;1415:København K;1416:København K;1417:København K;1418:København K;"
    "1419:København K;1420:København K;1421:København K;1422:København K;1423:København K;"
    "1424:København K;1425:København K;1426:København K;1427:København K;1428:København K;"
    "1429:København K;1430:København K;1431:København K;1432:København K;1433:København K;"
    "1434:København K;1435:København K;1436:København K;1437:København K;1438:København K;"
    "1439:København K;1440:København K;1441:København K;1450:København K;1451:København K;"
    "1452:København K;1453:København K;1454:København K;1455:København K;1456:København K;"
    "1457:København K;1458:København K;1459:København K;1460:København K;1461:København K;"
    "1462:København K;1463:København K;1464:København K;1465:København K;1466:København K;"
    "1467:København K;1468:København K;1470:København K;1471:København K;1472:København K;"
    "1473:København K;1501:København V;1502:København V;1503:København V;1504:København V;"
    "1505:København V;1506:København V;1507:København V;1508:København V;1509:København V;"
    "1510:København V;1550:København V;1551:København V;1552:København V;1553:København V;"
    "1554:København V;1555:København V;1556:København V;1557:København V;1558:København V;"
    "1559:København V;1560:København V;1561:København V;1562:København V;1563:København V;"
    "1564:København V;1567:København V;1568:København V;1569:København V;1570:København V;"
    "1571:København V;1572:København V;1573:København V;1574:København V;1575:København V;"
    "1576:København V;1577:København V;1600:København V;1601:København V;1602:København V;"
    "1603:København V;1604:København V;1605:København V;1606:København V;1607:København V;"
    "1608:København V;1609:København V;1610:København V;1611:København V;1612:København V;"
    "1613:København V;1614:København V;1615:København V;1616:København V;1617:København V;"
    "1618:København V;1619:København V;1620:København V;1621:København V;1622:København V;"
    "1623:København V;1624:København V;1631:København V;1632:København V;1633:København V;"
    "1634:København V;1635:København V;1650:København V;1651:København V;1652:København V;"
    "1653:København V;1654:København V;1655:København V;1656:København V;1657:København V;"
    "1658:København V;1659:København V;1660:København V;1661:København V;1662:København V;"
    "1663:København V;1664:København V;1665:København V;1666:København V;1667:København V;"
    "1668:København V;1669:København V;1670:København V;1671:København V;1672:København V;"
    "1673:København V;1674:København V;1675:København V;1676:København V;1677:København V;"
    "1699:København V;1700:København V;1701:København V;1702:København V;1703:København V;"
    "1704:København V;1705:København V;1706:København V;1707:København V;1708:København V;"
    "1709:København V;1710:København V;1711:København V;1712:København V;1713:København V;"
    "1714:København V;1715:København V;1716:København V;1717:København V;1718:København V;"
    "1719:København V;1720:København V;1721:København V;1722:København V;1723:København V;"
    "1724:København V;1725:København V;1726:København V;1727:København V;1728:København V;"
    "1729:København V;1730:København V;1731:København V;1732:København V;1733:København V;"
    "1734:København V;1735:København V;1736:København V;1737:København V;1738:København V;"
    "1739:København V;1748:København V;1749:København V;1750:København V;1751:København V;"
    "1752:København V;1753:København V;1754:København V;1755:København V;1756:København V;"
    "1757:København V;1758:København V;1759:København V;1760:København V;1761:København V;"
    "1762:København V;1763:København V;1764:København V;1765:København V;1766:København V;"
    "1770:København V;1771:København V;1772:København V;1773:København V;1774:København V;"
    "1775:København V;1777:København V;1778:København V;1782:København V;1800:Frederiksberg C;"
    "1801:Frederiksberg C;1802:Frederiksberg C;1803:Frederiksberg C;1804:Frederiksberg C;"
    "1805:Frederiksberg C;1806:Frederiksberg C;1807:Frederiksberg C;1808:Frederiksberg C;"
    "1809:Frederiksberg C;1810:Frederiksberg C;1811:Frederiksberg C;1812:Frederiksberg C;"
    "1813:Frederiksberg C;1814:Frederiksberg C;1815:Frederiksberg C;1816:Frederiksberg C;"
    "1817:Frederiksberg C;1818:Frederiksberg C;1819:Frederiksberg C;1820:Frederiksberg C;"
    "1822:Frederiksberg C;1823:Frederiksberg C;1824:Frederiksberg C;1825:Frederiksberg C;"
    "1826:Frederiksberg C;1827:Frederiksberg C;1828:Frederiksberg C;1829:Frederiksberg C;"
    "1850:Frederiksberg C;1851:Frederiksberg C;1852:Frederiksberg C;1853:Frederiksberg C;"
    "1854:Frederiksberg C;1855:Frederiksberg C;1856:Frederiksberg C;1857:Frederiksberg C;"
    "1860:Frederiksberg C;1861:Frederiksberg C;1862:Frederiksberg C;1863:Frederiksberg C;"
    "1864:Frederiksberg C;1865:Frederiksberg C;1866:Frederiksberg C;1867:Frederiksberg C;"
    "1868:Frederiksberg C;1870:Frederiksberg C;1871:Frederiksberg C;1872:Frederiksberg C;"
    "1873:Frederiksberg C;1874:Frederiksberg C;1875:Frederiksberg C;1876:Frederiksberg C;"
    "1877:Frederiksberg C;1878:Frederiksberg C;1879:Frederiksberg C;1900:Frederiksberg C;"
    "1901:Frederiksberg C;1902:Frederiksberg C;1903:Frederiksberg C;1904:Frederiksberg C;"
    "1905:Frederiksberg C;1906:Frederiksberg C;1908:Frederiksberg C;1909:Frederiksberg C;"
    "1910:Frederiksberg C;1911:Frederiksberg C;1912:Frederiksberg C;1913:Frederiksberg C;"
    "1914:Frederiksberg C;1915:Frederiksberg C;1916:Frederiksberg C;1917:Frederiksberg C;"
    "1920:Frederiksberg C;1921:Frederiksberg C;1922:Frederiksberg C;1923:Frederiksberg C;"
    "1924:Frederiksberg C;1925:Frederiksberg C;1926:Frederiksberg C;1927:Frederiksberg C;"
    "1928:Frederiksberg C;1931:Frederiksberg C;1950:Frederiksberg C;1951:Frederiksberg C;"
    "1952:Frederiksberg C;1953:Frederiksberg C;1954:Frederiksberg C;1955:Frederiksberg C;"
    "1956:Frederiksberg C;1957:Frederiksberg C;1958:Frederiksberg C;1959:Frederiksberg C;"
    "1960:Frederiksberg C;1961:Frederiksberg C;1962:Frederiksberg C;1963:Frederiksberg C;"
    "1964:Frederiksberg C;1965:Frederiksberg C;1966:Frederiksberg C;1967:Frederiksberg C;"
    "1970:Frederiksberg C;1971:Frederiksberg C;1972:Frederiksberg C;1973:Frederiksberg C;"
    "1974:Frederiksberg C;2000:Frederiksberg;2100:København Ø;2200:København N;2300:København S;"
    "2400:København NV;2450:København SV;2500:Valby;2600:Glostrup;2605:Brøndby;2610:Rødovre;"
    "2620:Albertslund;2625:Vallensbæk;2630:Taastrup;2635:Ishøj;2640:Hedehusene;2650:Hvidovre;"
    "2660:Brøndby Strand;2665:Vallensbæk Strand;2670:Greve;2680:Solrød Strand;2690:Karlslunde;"
    "2700:Brønshøj;2720:Vanløse;2730:Herlev;2740:Skovlunde;2750:Ballerup;2760:Måløv;2765:Smørum;"
    "2770:Kastrup;2791:Dragør;2800:Kongens Lyngby;2820:Gentofte;2830:Virum;2840:Holte;2850:Nærum;"
    "2860:Søborg;2870:Dyssegård;2880:Bagsværd;2900:Hellerup;2920:Charlottenlund;2930:Klampenborg;"
    "2942:Skodsborg;2950:Vedbæk;2960:Rungsted Kyst;2970:Hørsholm;2980:Kokkedal;2990:Nivå;3000:Helsingør;"
    "3050:Humlebæk;3060:Espergærde;3070:Snekkersten;3080:Tikøb;3100:Hornbæk;3120:Dronningmølle;"
    "3140:Ålsgårde;3150:Hellebæk;3200:Helsinge;3210:Vejby;3220:Tisvildeleje;3230:Græsted;3250:Gilleleje;"
    "3300:Frederiksværk;3310:Ølsted;3320:Skævinge;3330:Gørløse;3360:Liseleje;3370:Melby;3390:Hundested;"
    "3400:Hillerød;3450:Allerød;3460:Birkerød;3480:Fredensborg;3490:Kvistgård;3500:Værløse;3520:Farum;"
    "3540:Lynge;3550:Slangerup;3600:Frederikssund;3630:Jægerspris;3650:Ølstykke;3660:Stenløse;"
    "3670:Veksø Sjælland;3700:Rønne;3720:Aakirkeby;3730:Nexø;3740:Svaneke;3751:Østermarie;3760:Gudhjem;"
    "3770:Allinge;3782:Klemensker;3790:Hasle;4000:Roskilde;4040:Jyllinge;4050:Skibby;4060:Kirke Såby;"
    "4070:Kirke Hyllinge;4100:Ringsted;4129:Ringsted;4130:Viby Sjælland;4140:Borup;4160:Herlufmagle;"
    "4171:Glumsø;4173:Fjenneslev;4174:Jystrup Midtsj;4180:Sorø;4190:Munke Bjergby;4200:Slagelse;"
    "4220:Korsør;4230:Skælskør;4241:Vemmelev;4242:Boeslunde;4243:Rude;4250:Fuglebjerg;4261:Dalmose;"
    "4262:Sandved;4270:Høng;4281:Gørlev;4291:Ruds Vedby;4293:Dianalund;4295:Stenlille;4296:Nyrup;"
    "4300:Holbæk;4320:Lejre;4330:Hvalsø;4340:Tølløse;4350:Ugerløse;4360:Kirke Eskilstrup;"
    "4370:Store Merløse;4390:Vipperød;4400:Kalundborg;4420:Regstrup;4440:Mørkøv;4450:Jyderup;"
    "4460:Snertinge;4470:Svebølle;4480:Store Fuglede;4490:Jerslev Sjælland;4500:Nykøbing Sj;"
    "4520:Svinninge;4532:Gislinge;4534:Hørve;4540:Fårevejle;4550:Asnæs;4560:Vig;4571:Grevinge;"
    "4572:Nørre Asmindrup;4573:Højby;4581:Rørvig;4583:Sjællands Odde;4591:Føllenslev;4592:Sejerø;"
    "4593:Eskebjerg;4600:Køge;4621:Gadstrup;4622:Havdrup;4623:Lille Skensved;4632:Bjæverskov;4640:Fakse;"
    "4652:Hårlev;4653:Karise;4654:Fakse Ladeplads;4660:Store Heddinge;4671:Strøby;4672:Klippinge;"
    "4673:Rødvig Stevns;4681:Herfølge;4682:Tureby;4683:Rønnede;4684:Holmegaard;4690:Haslev;4700:Næstved;"
    "4720:Præstø;4733:Tappernøje;4735:Mern;4736:Karrebæksminde;4750:Lundby;4760:Vordingborg;"
    "4771:Kalvehave;4772:Langebæk;4773:Stensved;4780:Stege;4791:Borre;4792:Askeby;4793:Bogø By;"
    "4800:Nykøbing F;4840:Nørre Alslev;4850:Stubbekøbing;4862:Guldborg;4863:Eskilstrup;4871:Horbelev;"
    "4872:Idestrup;4873:Væggerløse;4874:Gedser;4880:Nysted;4891:Toreby L;4892:Kettinge;4894:Øster Ulslev;"
    "4895:Errindlev;4900:Nakskov;4912:Harpelunde;4913:Horslunde;4920:Søllested;4930:Maribo;4941:Bandholm;"
    "4943:Torrig L;4944:Fejø;4951:Nørreballe;4952:Stokkemarke;4953:Vesterborg;4960:Holeby;4970:Rødby;"
    "4983:Dannemare;4990:Sakskøbing;5000:Odense C;5029:Odense C;5100:Odense C;5200:Odense V;"
    "5210:Odense NV;5220:Odense SØ;5230:Odense M;5240:Odense NØ;5250:Odense SV;5260:Odense S;"
    "5270:Odense N;5290:Marslev;5300:Kerteminde;5320:Agedrup;5330:Munkebo;5350:Rynkeby;5370:Mesinge;"
    "5380:Dalby;5390:Martofte;5400:Bogense;5450:Otterup;5462:Morud;5463:Harndrup;5464:Brenderup Fyn;"
    "5466:Asperup;5471:Søndersø;5474:Veflinge;5485:Skamby;5491:Blommenslyst;5492:Vissenbjerg;"
    "5500:Middelfart;5540:Ullerslev;5550:Langeskov;5560:Aarup;5580:Nørre Aaby;5591:Gelsted;5592:Ejby;"
    "5600:Faaborg;5610:Assens;5620:Glamsbjerg;5631:Ebberup;5642:Millinge;5672:Broby;5683:Haarby;"
    "5690:Tommerup;5700:Svendborg;5750:Ringe;5762:Vester Skerninge;5771:Stenstrup;5772:Kværndrup;"
    "5792:Årslev;5800:Nyborg;5853:Ørbæk;5854:Gislev;5856:Ryslinge;5863:Ferritslev Fyn;5871:Frørup;"
    "5874:Hesselager;5881:Skårup Fyn;5882:Vejstrup;5883:Oure;5884:Gudme;5892:Gudbjerg Sydfyn;"
    "5900:Rudkøbing;5932:Humble;5935:Bagenkop;5953:Tranekær;5960:Marstal;5970:Ærøskøbing;5985:Søby Ærø;"
    "6000:Kolding;6040:Egtved;6051:Almind;6052:Viuf;6064:Jordrup;6070:Christiansfeld;6091:Bjert;"
    "6092:Sønder Stenderup;6093:Sjølund;6094:Hejls;6100:Haderslev;6200:Aabenraa;6230:Rødekro;"
    "6240:Løgumkloster;6261:Bredebro;6270:Tønder;6280:Højer;6300:Gråsten;6310:Broager;6320:Egernsund;"
    "6330:Padborg;6340:Kruså;6360:Tinglev;6372:Bylderup-Bov;6392:Bolderslev;6400:Sønderborg;"
    "6430:Nordborg;6440:Augustenborg;6470:Sydals;6500:Vojens;6510:Gram;6520:Toftlund;6534:Agerskov;"
    "6535:Branderup J;6541:Bevtoft;6560:Sommersted;6580:Vamdrup;6600:Vejen;6621:Gesten;6622:Bække;"
    "6623:Vorbasse;6630:Rødding;6640:Lunderskov;6650:Brørup;6660:Lintrup;6670:Holsted;6682:Hovborg;"
    "6683:Føvling;6690:Gørding;6700:Esbjerg;6701:Esbjerg;6705:Esbjerg Ø;6710:Esbjerg V;6715:Esbjerg N;"
    "6720:Fanø;6731:Tjæreborg;6740:Bramming;6752:Glejbjerg;6753:Agerbæk;6760:Ribe;6771:Gredstedbro;"
    "6780:Skærbæk;6792:Rømø;6800:Varde;6818:Årre;6823:Ansager;6830:Nørre Nebel;6840:Oksbøl;"
    "6851:Janderup Vestj;6852:Billum;6853:Vejers Strand;6854:Henne;6855:Outrup;6857:Blåvand;6862:Tistrup;"
    "6870:Ølgod;6880:Tarm;6893:Hemmet;6900:Skjern;6920:Videbæk;6933:Kibæk;6940:Lem St;6950:Ringkøbing;"
    "6960:Hvide Sande;6971:Spjald;6973:Ørnhøj;6980:Tim;6990:Ulfborg;7000:Fredericia;7029:Fredericia;"
    "7080:Børkop;7100:Vejle;7120:Vejle Øst;7130:Juelsminde;7140:Stouby;7150:Barrit;7160:Tørring;"
    "7171:Uldum;7173:Vonge;7182:Bredsten;7183:Randbøl;7184:Vandel;7190:Billund;7200:Grindsted;"
    "7250:Hejnsvig;7260:Sønder Omme;7270:Stakroge;7280:Sønder Felding;7300:Jelling;7321:Gadbjerg;"
    "7323:Give;7330:Brande;7361:Ejstrupholm;7362:Hampen;7400:Herning;7429:Herning;7430:Ikast;"
    "7441:Bording;7442:Engesvang;7451:Sunds;7470:Karup J;7480:Vildbjerg;7490:Aulum;7500:Holstebro;"
    "7540:Haderup;7550:Sørvad;7560:Hjerm;7570:Vemb;7600:Struer;7620:Lemvig;7650:Bøvlingbjerg;"
    "7660:Bækmarksbro;7673:Harboøre;7680:Thyborøn;7700:Thisted;7730:Hanstholm;7741:Frøstrup;7742:Vesløs;"
    "7752:Snedsted;7755:Bedsted Thy;7760:Hurup Thy;7770:Vestervig;7790:Thyholm;7800:Skive;7830:Vinderup;"
    "7840:Højslev;7850:Stoholm Jyll;7860:Spøttrup;7870:Roslev;7884:Fur;7900:Nykøbing M;7950:Erslev;"
    "7960:Karby;7970:Redsted M;7980:Vils;7990:Øster Assels;8000:Aarhus C;8100:Aarhus C;8200:Aarhus N;"
    "8210:Aarhus V;8220:Brabrand;8229:Risskov Ø;8230:Åbyhøj;8240:Risskov;8250:Egå;8260:Viby J;"
    "8270:Højbjerg;8300:Odder;8305:Samsø;8310:Tranbjerg J;8320:Mårslet;8330:Beder;8340:Malling;"
    "8350:Hundslund;8355:Solbjerg;8361:Hasselager;8362:Hørning;8370:Hadsten;8380:Trige;8381:Tilst;"
    "8382:Hinnerup;8400:Ebeltoft;8410:Rønde;8420:Knebel;8444:Balle;8450:Hammel;8462:Harlev J;8464:Galten;"
    "8471:Sabro;8472:Sporup;8500:Grenaa;8520:Lystrup;8530:Hjortshøj;8541:Skødstrup;8543:Hornslet;"
    "8544:Mørke;8550:Ryomgård;8560:Kolind;8570:Trustrup;8581:Nimtofte;8585:Glesborg;8586:Ørum Djurs;"
    "8592:Anholt;8600:Silkeborg;8620:Kjellerup;8632:Lemming;8641:Sorring;8643:Ans By;8653:Them;"
    "8654:Bryrup;8660:Skanderborg;8670:Låsby;8680:Ry;8700:Horsens;8721:Daugård;8722:Hedensted;"
    "8723:Løsning;8732:Hovedgård;8740:Brædstrup;8751:Gedved;8752:Østbirk;8762:Flemming;8763:Rask Mølle;"
    "8765:Klovborg;8766:Nørre Snede;8781:Stenderup;8783:Hornsyld;8800:Viborg;8830:Tjele;8831:Løgstrup;"
    "8832:Skals;8840:Rødkærsbro;8850:Bjerringbro;8860:Ulstrup;8870:Langå;8881:Thorsø;8882:Fårvang;"
    "8883:Gjern;8900:Randers;8950:Ørsted;8961:Allingåbro;8963:Auning;8970:Havndal;8981:Spentrup;"
    "8983:Gjerlev J;8990:Fårup;9000:Aalborg;9029:Aalborg;9100:Aalborg;9200:Aalborg SV;9210:Aalborg SØ;"
    "9220:Aalborg Øst;9230:Svenstrup J;9240:Nibe;9260:Gistrup;9270:Klarup;9280:Storvorde;9293:Kongerslev;"
    "9300:Sæby;9310:Vodskov;9320:Hjallerup;9330:Dronninglund;9340:Asaa;9352:Dybvad;9362:Gandrup;"
    "9370:Hals;9380:Vestbjerg;9381:Sulsted;9382:Tylstrup;9400:Nørresundby;9430:Vadum;9440:Aabybro;"
    "9460:Brovst;9480:Løkken;9490:Pandrup;9492:Blokhus;9493:Saltum;9500:Hobro;9510:Arden;9520:Skørping;"
    "9530:Støvring;9541:Suldrup;9550:Mariager;9560:Hadsund;9574:Bælum;9575:Terndrup;9600:Aars;"
    "9610:Nørager;9620:Aalestrup;9631:Gedsted;9632:Møldrup;9640:Farsø;9670:Løgstør;9681:Ranum;"
    "9690:Fjerritslev;9700:Brønderslev;9740:Jerslev J;9750:Østervrå;9760:Vrå;9800:Hjørring;9830:Tårs;"
    "9850:Hirtshals;9870:Sindal;9881:Bindslev;9900:Frederikshavn;9940:Læsø;9970:Strandby;9981:Jerup;"
    "9982:Ålbæk;9990:Skagen;"
)
POSTBYER = dict(x.split(":", 1) for x in POSTNR_TEKST.split(";") if ":" in x)


def ret_postby(adresse):
    """'Rønningevej 12, 5550 Kerteminde' -> 'Rønningevej 12, 5550 Langeskov'."""
    if not adresse:
        return adresse
    m = re.search(r"(?:^|,\s*)(\d{4})\s+([^,]+)$", adresse)
    if m and m.group(1) in POSTBYER and m.group(2).strip() != POSTBYER[m.group(1)]:
        return adresse[:m.start(2)] + POSTBYER[m.group(1)]
    return adresse


def aabn_kort(gps):
    import webbrowser
    webbrowser.open(f"https://www.google.com/maps?q={gps[0]:.6f},{gps[1]:.6f}")


class Steder:
    """Slår adresser op ud fra GPS-koordinater hos OpenStreetMap (Nominatim) – højst ét opslag i sekundet,
    og hvert sted kun én gang (gemmes i en cache)."""

    def __init__(self):
        self.cache = laes_json(STEDER_CACHE, {})
        # ret gamle adresser, hvor kommunen stod i stedet for postbyen
        def i_dk(k):
            try:
                lat, lon = (float(x) for x in k.split(","))
                return 54.4 < lat < 57.9 and 7.9 < lon < 15.3
            except ValueError:
                return False
        rettet = {k: (ret_postby(v) if i_dk(k) else v) for k, v in self.cache.items()}
        if rettet != self.cache:
            self.cache = rettet
            skriv_json(STEDER_CACHE, self.cache)
        self.koe = queue.Queue()
        self.venter = {}
        self.laas = threading.Lock()
        threading.Thread(target=self._arbejder, daemon=True).start()

    @staticmethod
    def noegle(gps):
        return f"{gps[0]:.4f},{gps[1]:.4f}"      # ca. 10 meter

    def tekst(self, gps):
        return self.cache.get(self.noegle(gps)) or f"{gps[0]:.5f}, {gps[1]:.5f}"

    def kendt(self, gps):
        return self.cache.get(self.noegle(gps))

    def slaa_op(self, gps, svar):
        k = self.noegle(gps)
        if k in self.cache:
            if self.cache[k]:
                svar(self.cache[k])
            return
        with self.laas:
            if k in self.venter:
                self.venter[k].append(svar)
                return
            self.venter[k] = [svar]
        self.koe.put((k, gps))

    def slaa_op_nu(self, gps, tidsgraense=8):
        """Venter på adressen (bruges i tegnevinduet). Returnerer navn eller None."""
        if self.kendt(gps):
            return self.kendt(gps)
        hændelse, ud = threading.Event(), []
        self.slaa_op(gps, lambda n: (ud.append(n), hændelse.set()))
        hændelse.wait(tidsgraense)
        return ud[0] if ud else None

    def _arbejder(self):
        import urllib.request
        import urllib.parse
        sidst = 0.0
        while True:
            k, gps = self.koe.get()
            time.sleep(max(0.0, 1.1 - (time.time() - sidst)))
            sidst = time.time()
            navn = None
            try:
                url = "https://nominatim.openstreetmap.org/reverse?" + urllib.parse.urlencode(
                    {"format": "jsonv2", "lat": gps[0], "lon": gps[1], "zoom": 18, "accept-language": "da"})
                req = urllib.request.Request(url, headers={"User-Agent": f"Sagsarkiv-Tommestokken/{VERSION}"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = json.loads(r.read().decode("utf-8"))
                a = data.get("address", {})
                vej = " ".join(x for x in (a.get("road") or a.get("pedestrian") or a.get("footway") or "",
                                           a.get("house_number") or "") if x)
                by = a.get("town") or a.get("city") or a.get("village") or a.get("hamlet") or a.get("municipality") or ""
                postnr = (a.get("postcode") or "").replace(" ", "")
                if a.get("country_code", "dk") == "dk" and postnr in POSTBYER:
                    by = POSTBYER[postnr]              # postbyen – ikke kommunen
                by = " ".join(x for x in (postnr, by) if x)
                navn = ", ".join(x for x in (vej, by) if x) or ", ".join(data.get("display_name", "").split(", ")[:2])
            except Exception as e:
                log_fejl(f"Stedopslag {gps}: {e}")
            if navn:
                self.cache[k] = navn
                skriv_json(STEDER_CACHE, self.cache)
            with self.laas:
                svar = self.venter.pop(k, [])
            for f in svar:
                try:
                    f(navn)
                except Exception:
                    pass


# ---------- søg i arkivet (læser teksten i billeder og PDF'er) ----------
ARKIV_REGISTER = "arkiv-register.json"
ARKIV_TYPER = BILLEDTYPER + DOKUMENTTYPER


def _fold(t):
    """Små bogstaver, og æ/ø/å = ae/oe/aa, så 'Hjørring' også findes som 'hjoerring'."""
    t = (t or "").casefold()
    return t.replace("æ", "ae").replace("ø", "oe").replace("å", "aa").replace("ä", "ae").replace("ö", "oe")


def laes_arkiv_register(rod):
    d = laes_json(os.path.join(rod, ARKIV_REGISTER), {})
    if not isinstance(d, dict) or "filer" not in d:
        d = {"version": 1, "filer": {}}
    return d


def gem_arkiv_register(rod, d):
    skriv_json(os.path.join(rod, ARKIV_REGISTER), d)


def arkiv_dato(sti, st):
    """Dato for en fil i arkivet: optagelsesdato for billeder, ellers År\\måned fra mappen, ellers fil-dato."""
    if sti.lower().endswith(BILLEDTYPER):
        try:
            ts, kilde = taget_info(sti, st)
            if kilde != "fil":
                return datetime.date.fromtimestamp(ts).isoformat()
        except Exception:
            pass
    dele = [x.lower() for x in re.split(r"[\\/]", sti)]
    maaneder = [m.lower() for m in MAANEDER]
    for i in range(len(dele) - 2, 0, -1):
        if dele[i] in maaneder and re.fullmatch(r"(19|20)\d\d", dele[i - 1]):
            return datetime.date(int(dele[i - 1]), maaneder.index(dele[i]) + 1, 1).isoformat()
        m = GAMMEL_MAANED.match(dele[i])
        if m:
            return datetime.date(int(m.group(1)), maaneder.index(m.group(2).lower()) + 1, 1).isoformat()
    return datetime.date.fromtimestamp(st.st_mtime).isoformat()


def laes_arkiv_fil(sti):
    """Teksten på hver side (billede = én side). Billeder uden tekst giver ['']."""
    if sti.lower().endswith(".pdf"):
        return side_tekster(sti)
    with Image.open(sti) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
    return [ocr_billede(img)]


def forhaand_arkiv(sti, side=1):
    """Billede af filen/siden til forhåndsvisningen."""
    if sti.lower().endswith(".pdf"):
        import pypdfium2 as pdfium
        with open(sti, "rb") as f:
            pdf = pdfium.PdfDocument(f.read())
        try:
            s = pdf[max(0, min(side - 1, len(pdf) - 1))]
            return s.render(scale=150 / 72).to_pil().convert("RGB")
        finally:
            pdf.close()
    with Image.open(sti) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((2200, 2200))
        return img


def uddrag(tekst, ord_, bredde=90):
    """Et lille stykke af teksten omkring det første søgeord."""
    t = re.sub(r"\s+", " ", tekst or "").strip()
    if not t:
        return ""
    ft = _fold(t)
    pos = min([p for p in (ft.find(o) for o in ord_) if p >= 0], default=0)
    start = max(0, pos - bredde // 3)
    s = t[start:start + bredde]
    return ("…" if start else "") + s + ("…" if start + bredde < len(t) else "")


def drej_pdf_side(sti, side0, grader=90):
    import pypdfium2 as pdfium
    with open(sti, "rb") as f:
        pdf = pdfium.PdfDocument(f.read())
    try:
        s = pdf[side0]
        s.set_rotation((s.get_rotation() + grader) % 360)
        tmp = sti + ".tmp"
        pdf.save(tmp)
    finally:
        pdf.close()
    os.replace(tmp, sti)


class RetArkivFil(tk.Toplevel):
    """Ret en fil fundet i arkivet: navn, mappe, dato og den læste tekst – og tegn/skriv på billeder
    eller drej/slet sider i PDF'er."""

    def __init__(self, soeg, rel, post, side):
        super().__init__(soeg)
        self.soeg, self.rel, self.post = soeg, rel, dict(post)
        self.rod = soeg.rod
        self.sti = os.path.join(self.rod, rel)
        self.er_pdf = rel.lower().endswith(".pdf")
        self.sider = list(post.get("sider") or [""])
        self.side = max(1, min(side, len(self.sider)))
        F = FARVE
        self.configure(bg=F["panel"])
        self.title("Rediger fil i arkivet")
        self.transient(soeg)
        self.grab_set()
        self.geometry("980x660")
        self.minsize(820, 560)

        venstre = ttk.Frame(self, style="Panel.TFrame", padding=(20, 16))
        venstre.pack(side="left", fill="both", expand=True)
        self.visning = ZoomBillede(self)
        self.visning.configure(width=400)
        self.visning.pack_propagate(False)
        self.visning.pack(side="right", fill="both")

        def label(r, t):
            ttk.Label(venstre, text=t, style="Panel.TLabel", font=(SKRIFT, 10, "bold")).grid(
                row=r, column=0, sticky="w", pady=6, padx=(0, 12))

        navn, self.ext = os.path.splitext(os.path.basename(rel))
        self.navn = tk.StringVar(value=navn)
        label(0, "Navn")
        nf = ttk.Frame(venstre, style="Panel.TFrame")
        nf.grid(row=0, column=1, sticky="we")
        e = ttk.Entry(nf, textvariable=self.navn, width=40, font=(SKRIFT, 11))
        e.pack(side="left", fill="x", expand=True)
        ttk.Label(nf, text=self.ext, style="PanelDaempet.TLabel").pack(side="left", padx=6)

        label(1, "Mappe")
        mapper = sorted({os.path.dirname(r) for r in soeg.d["filer"]} | {os.path.dirname(rel)}, key=str.casefold)
        self.mappe = tk.StringVar(value=os.path.dirname(rel))
        mb = ttk.Combobox(venstre, textvariable=self.mappe, values=mapper, width=44, font=(SKRIFT, 10))
        mb.grid(row=1, column=1, sticky="we")
        saet_tip(mb, "Mappen i arkivet. Vælg en anden, eller skriv et nyt navn\n– så laves mappen.")

        label(2, "Dato")
        df = ttk.Frame(venstre, style="Panel.TFrame")
        df.grid(row=2, column=1, sticky="w")
        d = post.get("dato", "")
        self.dato = tk.StringVar(value=f"{d[8:10]}-{d[5:7]}-{d[:4]}" if len(d) >= 10 else "")
        ttk.Entry(df, textvariable=self.dato, width=12, font=(SKRIFT, 11)).pack(side="left")
        ttk.Label(df, text="dd-mm-åååå", style="PanelDaempet.TLabel").pack(side="left", padx=8)
        self.flyt_maaned = tk.BooleanVar(value=False)
        self.flyt_cb = ttk.Checkbutton(df, text="Læg i årstal › måned for datoen", variable=self.flyt_maaned,
                                       command=self.foreslaa_mappe, style="Panel.TCheckbutton")
        self.flyt_cb.pack(side="left", padx=(12, 0))

        label(3, "Side" if self.er_pdf else "")
        sf = ttk.Frame(venstre, style="Panel.TFrame")
        sf.grid(row=3, column=1, sticky="w")
        if self.er_pdf:
            self.side_lbl = ttk.Label(sf, text="", style="Panel.TLabel", width=12)
            ttk.Button(sf, text="◀", width=3, command=lambda: self.skift_side(-1)).pack(side="left")
            self.side_lbl.pack(side="left", padx=6)
            ttk.Button(sf, text="▶", width=3, command=lambda: self.skift_side(1)).pack(side="left")
            ttk.Button(sf, text="Drej siden", command=self.drej).pack(side="left", padx=(14, 0))
            ttk.Button(sf, text="Slet siden", style="Roed.TButton", command=self.slet_side).pack(side="left", padx=6)
        else:
            ttk.Button(sf, text="Tegn og skriv på billedet…", style="Lilla.TButton",
                       command=self.tegn).pack(side="left")

        ttk.Label(venstre, text="LÆST TEKST – kan rettes, så søgningen finder det rigtige",
                  style="Sektion.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(14, 4))
        tf = tk.Frame(venstre, bg="white", highlightthickness=1, highlightbackground=F["kant2"])
        tf.grid(row=5, column=0, columnspan=2, sticky="nsew")
        self.tekst = tk.Text(tf, wrap="word", bd=0, font=(SKRIFT, 10), fg=F["tekst"], padx=10, pady=8, undo=True)
        sbt = ttk.Scrollbar(tf, orient="vertical", command=self.tekst.yview)
        self.tekst.configure(yscrollcommand=sbt.set)
        sbt.pack(side="right", fill="y")
        self.tekst.pack(fill="both", expand=True)
        venstre.grid_rowconfigure(5, weight=1)
        venstre.grid_columnconfigure(1, weight=1)

        knapper = ttk.Frame(venstre, style="Panel.TFrame")
        knapper.grid(row=6, column=0, columnspan=2, sticky="we", pady=(14, 0))
        ttk.Button(knapper, text="Læs teksten igen", command=self.laes_igen).pack(side="left")
        ttk.Button(knapper, text="Annullér", command=self.destroy).pack(side="right")
        ttk.Button(knapper, text="Gem", style="Blaa.TButton", command=self.gem).pack(side="right", padx=8)
        self.info = ttk.Label(venstre, text="", style="PanelDaempet.TLabel")
        self.info.grid(row=7, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.bind("<Escape>", lambda e: self.destroy())
        self.vis_side()
        e.focus_set()
        e.select_range(0, "end")

    # --- sider og tekst ---
    def husk_tekst(self):
        self.sider[self.side - 1] = self.tekst.get("1.0", "end-1c").strip()

    def vis_side(self):
        self.tekst.delete("1.0", "end")
        self.tekst.insert("1.0", self.sider[self.side - 1] if self.side <= len(self.sider) else "")
        if self.er_pdf:
            self.side_lbl.config(text=f"{self.side} af {len(self.sider)}")
        try:
            self.visning.saet(forhaand_arkiv(self.sti, self.side))
        except Exception as e:
            self.visning.saet(None, f"Kan ikke vises: {e}")

    def skift_side(self, d):
        ny = self.side + d
        if 1 <= ny <= len(self.sider):
            self.husk_tekst()
            self.side = ny
            self.vis_side()

    def drej(self):
        try:
            drej_pdf_side(self.sti, self.side - 1)
        except Exception as e:
            messagebox.showerror("Kunne ikke dreje siden", str(e), parent=self)
            return
        self.husk_tekst()
        self.vis_side()
        self.gem_register_straks()
        self.info.config(text=f"Side {self.side} er drejet og gemt i PDF'en.")

    def slet_side(self):
        if len(self.sider) <= 1:
            messagebox.showinfo("Sidste side", "Det er den eneste side. Slet hele filen i Stifinder i stedet.",
                                parent=self)
            return
        if not messagebox.askyesno("Slet siden", f"Slette side {self.side} af {len(self.sider)} fra PDF'en?\n\n"
                                   "Det kan ikke fortrydes.", parent=self):
            return
        try:
            fjern_sider(self.sti, [self.side - 1])
        except Exception as e:
            messagebox.showerror("Kunne ikke slette siden", str(e), parent=self)
            return
        del self.sider[self.side - 1]
        self.side = min(self.side, len(self.sider))
        self.vis_side()
        self.gem_register_straks()
        self.info.config(text="Siden er slettet fra PDF'en.")

    def gem_register_straks(self):
        """Efter ændringer i selve filen: gem ny tid og siderne, så filen ikke læses forfra."""
        try:
            self.soeg.d["filer"][self.rel] = dict(self.post, mtime=os.stat(self.sti).st_mtime, sider=list(self.sider))
            gem_arkiv_register(self.rod, self.soeg.d)
        except OSError:
            pass

    def tegn(self):
        Tegner(self.soeg.app, self.sti)
        self.info.config(text="Når du har gemt tegningen, læses billedet igen næste gang du trykker 'Læs nye filer'.")

    def laes_igen(self):
        self.config(cursor="watch")
        self.update()
        try:
            self.sider = [re.sub(r"[ \t]+", " ", t or "").strip() for t in laes_arkiv_fil(self.sti)] or [""]
        except Exception as e:
            messagebox.showerror("Kunne ikke læse filen", str(e), parent=self)
        self.config(cursor="")
        self.side = min(self.side, len(self.sider))
        self.vis_side()
        self.gem_register_straks()
        self.info.config(text="Teksten er læst igen.")

    def foreslaa_mappe(self):
        if not self.flyt_maaned.get():
            return
        d = laes_dato_felt(self.dato.get())
        if not d:
            messagebox.showinfo("Dato mangler", "Skriv først en dato (dd-mm-åååå).", parent=self)
            self.flyt_maaned.set(False)
            return
        dele = re.split(r"[\\/]", self.mappe.get())
        maaneder = [m.lower() for m in MAANEDER]
        # behold evt. undermappe (fx 'Tag Hansen') der ligger under en gammel måned
        rest = []
        for i in range(len(dele) - 1, 0, -1):
            if dele[i].lower() in maaneder and re.fullmatch(r"(19|20)\d\d", dele[i - 1]):
                rest = dele[i + 1:]
                break
        self.mappe.set(os.path.join(str(d.year), maaneder[d.month - 1], *rest))

    # --- gem ---
    def gem(self):
        self.husk_tekst()
        navn = self.navn.get().strip()
        if not navn or re.search(r'[<>:"/\\|?*]', navn):
            messagebox.showwarning("Ugyldigt navn", 'Navnet må ikke være tomt eller indeholde  < > : " / \\ | ? *',
                                   parent=self)
            return
        dato_txt = self.dato.get().strip()
        d = laes_dato_felt(dato_txt) if dato_txt else None
        if dato_txt and not d:
            messagebox.showwarning("Ugyldig dato", "Skriv datoen som dd-mm-åååå, fx 06-04-2026.", parent=self)
            return
        mappe_rel = os.path.normpath(self.mappe.get().strip() or ".")
        if mappe_rel.startswith("..") or os.path.isabs(mappe_rel):
            messagebox.showwarning("Ugyldig mappe", "Mappen skal ligge inde i arkivet.", parent=self)
            return
        ny_sti = os.path.join(self.rod, mappe_rel, navn + self.ext)
        if os.path.normcase(os.path.abspath(ny_sti)) != os.path.normcase(os.path.abspath(self.sti)):
            if os.path.exists(ny_sti) and os.path.normcase(ny_sti) != os.path.normcase(self.sti):
                messagebox.showwarning("Navnet findes", f"Der ligger allerede en fil med navnet\n{navn + self.ext}\n"
                                       "i den mappe.", parent=self)
                return
            try:
                os.makedirs(os.path.dirname(ny_sti), exist_ok=True)
                shutil.move(self.sti, ny_sti)
            except OSError as e:
                messagebox.showerror("Kunne ikke flytte/omdøbe", str(e), parent=self)
                return
            # slet den gamle mappe hvis den er blevet tom – og tomme måneds-/årsmapper ovenover
            ryd_tomme_op(os.path.dirname(self.sti), self.rod)
        ny_rel = rel_sti(self.rod, ny_sti)
        post = dict(self.post, sider=list(self.sider))
        if d:
            post["dato"] = d.isoformat()
        try:
            post["mtime"] = os.stat(ny_sti).st_mtime
        except OSError:
            pass
        self.soeg.d["filer"].pop(self.rel, None)
        self.soeg.d["filer"][ny_rel] = post
        gem_arkiv_register(self.rod, self.soeg.d)
        self.destroy()
        self.soeg.vis_resultater(vaelg=(ny_rel, self.side))
        self.soeg.status.config(text=f"✓ Gemt: {ny_rel}", foreground="#047857")


class ArkivSoeg(tk.Toplevel):
    """Søg i arkivet på samme måde som i følgesedlerne: programmet læser teksten på alle billeder og
    PDF'er (også scannede), så man kan søge efter fx et navn, en adresse eller et varenummer."""

    def __init__(self, app, rod):
        super().__init__(app)
        self.app, self.rod = app, rod
        F = FARVE
        self.configure(bg=F["bg"])
        self.title(f"Søg i arkivet – {rod}")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1300, sw - 60)}x{min(860, sh - 90)}")
        self.minsize(900, 560)
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass
        self.d = laes_arkiv_register(rod)
        self.stop = False
        self.koerer = False
        self.sortering = (app.ind.get("arkiv_sortering", "dato"), app.ind.get("arkiv_faldende", True))

        top = ttk.Frame(self, style="Panel.TFrame", padding=(18, 12))
        top.pack(fill="x")
        ttk.Label(top, text="Søg", style="Panel.TLabel", font=(SKRIFT, 11, "bold")).pack(side="left")
        self.soeg = tk.StringVar()
        felt = ttk.Entry(top, textvariable=self.soeg, width=32, font=(SKRIFT, 11))
        felt.pack(side="left", padx=(8, 16))
        saet_tip(felt, "Skriv et eller flere ord – fx et navn, en adresse, et varenummer.\n"
                       "Alle ordene skal stå på siden (eller i filnavnet/mappen).")
        ttk.Label(top, text="Type", style="PanelDaempet.TLabel").pack(side="left")
        self.type = tk.StringVar(value="Alle")
        ttk.Combobox(top, textvariable=self.type, state="readonly", width=12,
                     values=["Alle", "Med tekst", "PDF", "Billeder"]).pack(side="left", padx=8)
        ttk.Label(top, text="År", style="PanelDaempet.TLabel").pack(side="left", padx=(8, 0))
        self.aar = tk.StringVar(value="Alle")
        self.aar_boks = ttk.Combobox(top, textvariable=self.aar, state="readonly", width=6)
        self.aar_boks.pack(side="left", padx=8)
        ttk.Label(top, text="Måned", style="PanelDaempet.TLabel").pack(side="left")
        self.maaned = tk.StringVar(value="Alle")
        ttk.Combobox(top, textvariable=self.maaned, state="readonly", width=10,
                     values=["Alle"] + [m.lower() for m in MAANEDER]).pack(side="left", padx=8)
        self.opd_knap = ttk.Button(top, text="Læs nye filer", style="Teal.TButton", command=self.opdater_register)
        self.opd_knap.pack(side="right")
        saet_tip(self.opd_knap, "Læs teksten i de filer i arkivet, der er kommet til eller ændret\n"
                                "siden sidst. Første gang kan det tage et stykke tid.")
        self.stop_knap = ttk.Button(top, text="Stop", style="Roed.TButton", command=self.stop_nu)
        tk.Frame(self, bg=F["kant"], height=1).pack(fill="x")

        bund = ttk.Frame(self, style="Panel.TFrame", padding=(18, 10))
        bund.pack(side="bottom", fill="x")
        tk.Frame(self, bg=F["kant"], height=1).pack(side="bottom", fill="x")
        self.status = ttk.Label(bund, text="", style="PanelDaempet.TLabel")
        self.status.pack(side="left")
        self.fremskridt = ttk.Progressbar(bund, length=180, mode="determinate")
        ttk.Button(bund, text="Luk", command=self.luk).pack(side="right")
        ttk.Button(bund, text="Vis i mappe", command=self.vis_i_mappe).pack(side="right", padx=6)
        ttk.Button(bund, text="Åbn", style="Blaa.TButton", command=self.aabn).pack(side="right")
        ttk.Button(bund, text="Rediger…", style="Lilla.TButton", command=self.rediger).pack(side="right", padx=6)
        ttk.Button(bund, text="Skift arkiv…", command=self.skift_arkiv).pack(side="right", padx=(6, 18))

        # forhåndsvisning til højre (med zoom) + teksten der er læst
        hoejre = tk.Frame(self, bg=F["bg"], width=540)
        hoejre.pack_propagate(False)
        hoejre.pack(side="right", fill="both")
        self.visning = ZoomBillede(hoejre, dobbelt_aabner=self.aabn)
        self.visning.pack(fill="both", expand=True)
        tekstramme = tk.Frame(hoejre, bg="white", highlightthickness=1, highlightbackground=F["kant"])
        tekstramme.pack(fill="x")
        tk.Label(tekstramme, text="LÆST TEKST", bg="white", fg="#8b8fb0", font=(SKRIFT, 8, "bold"),
                 anchor="w").pack(fill="x", padx=10, pady=(6, 0))
        self.tekstfelt = tk.Text(tekstramme, height=8, wrap="word", bd=0, font=(SKRIFT, 9),
                                 fg=F["tekst"], bg="white", padx=10, pady=4)
        self.tekstfelt.pack(fill="x")
        self.tekstfelt.tag_configure("hit", background="#fde68a")
        self.tekstfelt.config(state="disabled")
        self._vist = None

        ramme = ttk.Frame(self, padding=(12, 10))
        ramme.pack(side="left", fill="both", expand=True)
        kol = ("dato", "fil", "side", "uddrag", "mappe")
        self.overskrifter = {"dato": "Dato", "fil": "Fil", "side": "Side", "uddrag": "Tekst", "mappe": "Mappe"}
        self.liste = ttk.Treeview(ramme, columns=kol, show="headings", selectmode="browse")
        for k, b in (("dato", 90), ("fil", 170), ("side", 50), ("uddrag", 300), ("mappe", 160)):
            self.liste.heading(k, text=self.overskrifter[k], command=lambda k=k: self.sorter_efter(k))
            self.liste.column(k, width=b, anchor="w", stretch=(k in ("uddrag", "mappe")))
        sb = ttk.Scrollbar(ramme, orient="vertical", command=self.liste.yview)
        self.liste.configure(yscrollcommand=sb.set)
        self.liste.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.liste.bind("<<TreeviewSelect>>", lambda e: self.vis_valgt())
        self.liste.bind("<Double-1>", lambda e: self.aabn())
        self.liste.bind("<Return>", lambda e: self.aabn())
        self.liste.bind("<F2>", lambda e: self.rediger())
        self.liste.bind("<Button-3>", self.hoejreklik)

        self._soeg_job = None
        self.soeg.trace_add("write", lambda *a: self.vent_og_vis())
        for w in top.winfo_children():
            if isinstance(w, ttk.Combobox):
                w.bind("<<ComboboxSelected>>", lambda e: self.vis_resultater())
        self.protocol("WM_DELETE_WINDOW", self.luk)
        self.transient(app)
        felt.focus_set()
        self.vis_resultater()
        self.after(300, self.tjek_mangler)

    # --- register ---
    def alle_filer(self):
        spring = {os.path.normcase(os.path.abspath(m)) for m in self.app.ind.get("spring_over", [])}
        for mappe, mapper, filer in os.walk(self.rod):
            mapper[:] = [m for m in mapper if not m.startswith(".") and m.lower() not in SPRING_OVER
                         and os.path.normcase(os.path.abspath(os.path.join(mappe, m))) not in spring]
            for n in filer:
                if n.lower().endswith(ARKIV_TYPER) and not n.endswith(".tmp"):
                    yield os.path.join(mappe, n)

    def filer_der_mangler(self):
        ud = []
        for sti in self.alle_filer():
            post = self.d["filer"].get(rel_sti(self.rod, sti))
            try:
                st = os.stat(sti)
                if not post or abs(post.get("mtime", 0) - st.st_mtime) > 1:
                    if getattr(st, "st_file_attributes", 0) & I_SKYEN and post:
                        continue          # kun i skyen – brug den tekst vi har
                    ud.append(sti)
            except OSError:
                pass
        return ud

    def tjek_mangler(self):
        self.config(cursor="watch")
        self.update()
        mangler = self.filer_der_mangler()
        self.config(cursor="")
        if not mangler:
            return
        if not self.d["filer"]:
            if messagebox.askyesno(
                    "Læs arkivet",
                    f"Programmet skal først læse teksten på filerne i arkivet ({len(mangler)} billeder og PDF'er).\n\n"
                    "Første gang kan det tage et stykke tid (ca. 1 sekund pr. fil). Du kan stoppe undervejs, "
                    "og næste gang læses kun de nye filer.\n\nVil du starte nu?", parent=self):
                self.opdater_register(mangler)
            else:
                self.status.config(text=f"{len(mangler)} fil(er) er ikke læst endnu – tryk 'Læs nye filer'.",
                                   foreground="#b45309")
        else:
            self.status.config(text=f"{len(mangler)} ny(e) eller ændrede fil(er) er ikke læst endnu – "
                                    "tryk 'Læs nye filer'.", foreground="#b45309")

    def stop_nu(self):
        self.stop = True

    def opdater_register(self, mangler=None):
        if self.koerer:
            return
        self.koerer, self.stop = True, False
        if mangler is None:
            self.config(cursor="watch")
            self.update()
            mangler = self.filer_der_mangler()
        findes = {rel_sti(self.rod, s) for s in self.alle_filer()}
        for r in list(self.d["filer"]):
            if r not in findes:
                del self.d["filer"][r]
        self.opd_knap.config(state="disabled")
        self.stop_knap.pack(side="right", padx=8)
        self.fremskridt.config(maximum=max(1, len(mangler)), value=0)
        self.fremskridt.pack(side="left", padx=12)
        start = time.time()
        laest = 0
        for i, sti in enumerate(mangler, 1):
            if self.stop or not self.winfo_exists():
                break
            rest = ""
            if i > 3:
                sek = (time.time() - start) / (i - 1) * (len(mangler) - i + 1)
                rest = f"  ·  ca. {int(sek // 60)} min. {int(sek % 60)} sek. tilbage" if sek >= 60 else \
                    f"  ·  ca. {int(sek)} sek. tilbage"
            self.status.config(text=f"Læser {i} af {len(mangler)}: {os.path.basename(sti)}{rest}",
                               foreground=FARVE["daempet"])
            self.fremskridt.config(value=i - 1)
            self.config(cursor="watch")
            self.update()
            try:
                st = os.stat(sti)
                sider = laes_arkiv_fil(sti)
                self.d["filer"][rel_sti(self.rod, sti)] = {
                    "mtime": st.st_mtime, "dato": arkiv_dato(sti, st),
                    "sider": [re.sub(r"[ \t]+", " ", t or "").strip() for t in sider]}
                laest += 1
            except Exception as e:
                log_fejl(f"Arkiv: {sti}: {e}")
            if i % 10 == 0:
                gem_arkiv_register(self.rod, self.d)
        gem_arkiv_register(self.rod, self.d)
        self.koerer = False
        if not self.winfo_exists():
            return
        self.config(cursor="")
        self.stop_knap.pack_forget()
        self.fremskridt.pack_forget()
        self.opd_knap.config(state="normal")
        self.vis_resultater()
        med_tekst = sum(1 for p in self.d["filer"].values() if any(p.get("sider", [])))
        tekst = (f"Stoppet – {laest} fil(er) læst. Tryk 'Læs nye filer' for at fortsætte." if self.stop else
                 f"✓ Arkivet er læst: {len(self.d['filer'])} filer, heraf {med_tekst} med tekst.")
        self.status.config(text=tekst, foreground="#b45309" if self.stop else "#047857")

    def luk(self):
        self.stop = True
        if self.koerer:
            gem_arkiv_register(self.rod, self.d)
        self.destroy()

    def skift_arkiv(self):
        ny = self.app.arkiv_mappe(spoerg=True, parent=self)
        if ny and os.path.normcase(ny) != os.path.normcase(self.rod):
            self.luk()
            ArkivSoeg(self.app, ny)

    # --- søgning ---
    def vent_og_vis(self):
        if self._soeg_job:
            self.after_cancel(self._soeg_job)
        self._soeg_job = self.after(250, self.vis_resultater)

    def vis_resultater(self, vaelg=None):
        self._soeg_job = None
        filer = self.d["filer"]
        aar = sorted({p.get("dato", "")[:4] for p in filer.values() if p.get("dato")}, reverse=True)
        self.aar_boks.config(values=["Alle"] + aar)
        ord_ = [_fold(o) for o in self.soeg.get().split() if o.strip()]
        valgt_aar, valgt_md, typ = self.aar.get(), self.maaned.get(), self.type.get()
        rækker = []
        for rel, p in filer.items():
            dato = p.get("dato", "")
            if valgt_aar != "Alle" and dato[:4] != valgt_aar:
                continue
            if valgt_md != "Alle" and (len(dato) < 7 or MAANEDER[int(dato[5:7]) - 1].lower() != valgt_md):
                continue
            er_pdf = rel.lower().endswith(".pdf")
            sider = p.get("sider") or [""]
            if typ == "PDF" and not er_pdf or typ == "Billeder" and er_pdf:
                continue
            if typ == "Med tekst" and not any(len(s) > 15 for s in sider):
                continue
            navn = _fold(rel)
            if not ord_:
                rækker.append((rel, p, 1, sider[0]))
                continue
            fundet = False
            for nr, s in enumerate(sider, 1):
                hø = _fold(s) + " " + navn
                if all(o in hø for o in ord_):
                    rækker.append((rel, p, nr, s))
                    fundet = True
            if not fundet and len(sider) > 1:     # ordene står på forskellige sider i samme PDF
                hø = _fold(" ".join(sider)) + " " + navn
                if all(o in hø for o in ord_):
                    rækker.append((rel, p, 1, sider[0]))
        kol, faldende = self.sortering
        noegle = {"dato": lambda r: (r[1].get("dato", ""), r[0].casefold(), r[2]),
                  "fil": lambda r: (os.path.basename(r[0]).casefold(), r[2]),
                  "side": lambda r: (r[2], r[0].casefold()),
                  "uddrag": lambda r: (_fold(r[3])[:40], r[0].casefold()),
                  "mappe": lambda r: (os.path.dirname(r[0]).casefold(), os.path.basename(r[0]).casefold())}[kol]
        rækker.sort(key=noegle, reverse=faldende)
        for k, t in self.overskrifter.items():
            self.liste.heading(k, text=t + ("  ▼" if faldende else "  ▲") if k == kol else t)
        self.liste.delete(*self.liste.get_children())
        self.rækker = {}
        self._vist = None
        self.ord_ = ord_
        for i, (rel, p, nr, s) in enumerate(rækker[:3000]):
            iid = str(i)
            self.rækker[iid] = (rel, p, nr, s)
            d = p.get("dato", "")
            vis_dato = f"{d[8:10]}-{d[5:7]}-{d[:4]}" if len(d) >= 10 else d
            antal = len(p.get("sider") or [""])
            self.liste.insert("", "end", iid=iid, values=(
                vis_dato, os.path.basename(rel), f"{nr}/{antal}" if antal > 1 else "",
                uddrag(s, ord_) or "(ingen tekst)", os.path.dirname(rel) or "."))
        if not self.koerer:
            tekst = f"{len(rækker)} fundet" + (f" (viser de første 3000)" if len(rækker) > 3000 else "") + \
                    f"  ·  {len(filer)} filer i registret."
            self.status.config(text=tekst, foreground=FARVE["daempet"])
        if rækker:
            iid = "0"
            if vaelg:
                iid = next((k for k, r in self.rækker.items() if r[0] == vaelg[0] and r[2] == vaelg[1]),
                           next((k for k, r in self.rækker.items() if r[0] == vaelg[0]), "0"))
            self.liste.selection_set(iid)
            self.liste.see(iid)
        else:
            self.visning.saet(None, "Intet fundet" if filer else "Arkivet er ikke læst endnu")
            self.vis_tekst("")

    def sorter_efter(self, kol):
        gammel, faldende = self.sortering
        self.sortering = (kol, not faldende) if kol == gammel else (kol, kol == "dato")
        self.app.ind["arkiv_sortering"], self.app.ind["arkiv_faldende"] = self.sortering
        self.app.gem()
        self.vis_resultater()

    def valgt(self):
        v = self.liste.selection()
        return self.rækker.get(v[0]) if v else None

    def vis_tekst(self, tekst):
        self.tekstfelt.config(state="normal")
        self.tekstfelt.delete("1.0", "end")
        self.tekstfelt.insert("1.0", tekst or "(Der blev ikke fundet nogen tekst på denne side.)")
        # marker søgeordene
        if tekst:
            ft = _fold(tekst)
            for o in getattr(self, "ord_", []):
                start = 0
                while o and (p := ft.find(o, start)) >= 0:
                    self.tekstfelt.tag_add("hit", f"1.0+{p}c", f"1.0+{p + len(o)}c")
                    start = p + len(o)
            forste = self.tekstfelt.tag_ranges("hit")
            if forste:
                self.tekstfelt.see(forste[0])
        self.tekstfelt.config(state="disabled")

    def vis_valgt(self):
        r = self.valgt()
        if not r:
            return
        rel, p, nr, s = r
        self.vis_tekst(s)
        if self._vist == (rel, nr):
            return
        self._vist = (rel, nr)
        sti = os.path.join(self.rod, rel)
        try:
            self.visning.saet(forhaand_arkiv(sti, nr))
        except Exception as e:
            self.visning.saet(None, f"Kan ikke vises: {e}")

    def aabn(self):
        r = self.valgt()
        if r:
            self.app.aabn(os.path.join(self.rod, r[0]))

    def rediger(self):
        r = self.valgt()
        if not r:
            messagebox.showinfo("Vælg en fil", "Klik på en fil i listen først.", parent=self)
            return
        if not os.path.exists(os.path.join(self.rod, r[0])):
            messagebox.showwarning("Filen findes ikke", "Filen er flyttet eller slettet – tryk 'Læs nye filer'.",
                                   parent=self)
            return
        self._vist = None
        RetArkivFil(self, r[0], r[1], r[2])

    def hoejreklik(self, e):
        iid = self.liste.identify_row(e.y)
        if not iid:
            return
        self.liste.selection_set(iid)
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Rediger…  (F2)", command=self.rediger)
        m.add_command(label="Åbn", command=self.aabn)
        m.add_command(label="Vis i mappe", command=self.vis_i_mappe)
        m.tk_popup(e.x_root, e.y_root)

    def vis_i_mappe(self):
        r = self.valgt()
        if r:
            self.app.aabn_mappe(os.path.join(self.rod, r[0]))


# ---------- opdatering fra GitHub ----------
OPDATER_REPO = "amigoogfutte/Tommestokken"
OPDATER_GREN = "main"
OPDATER_FIL = "nyeste_billeder.py"


def version_tal(v):
    """'5.10.1' -> (5, 10, 1), så versioner kan sammenlignes rigtigt."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4])


def hent_ny_version(timeout=15):
    """Henter programfilen fra GitHub. Returnerer (version, kildetekst, nye punkter i versionshistorikken)."""
    import urllib.request
    hoved = {"User-Agent": f"Sagsarkiv-Tommestokken/{VERSION}", "Cache-Control": "no-cache"}
    gren = OPDATER_GREN
    try:   # find den seneste ændring – raw-filen for netop den kan ikke være en gammel kopi i cachen
        api = urllib.request.Request(f"https://api.github.com/repos/{OPDATER_REPO}/commits/{OPDATER_GREN}",
                                     headers=dict(hoved, Accept="application/vnd.github.sha"))
        with urllib.request.urlopen(api, timeout=timeout) as svar:
            sha = svar.read().decode("ascii", "ignore").strip()
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            gren = sha
    except Exception:
        pass                                      # fx for mange opslag – brug grenen som før
    url = (f"https://raw.githubusercontent.com/{OPDATER_REPO}/{gren}/{OPDATER_FIL}"
           f"?t={int(time.time())}")              # undgå en gammel kopi i cachen
    req = urllib.request.Request(url, headers=hoved)
    with urllib.request.urlopen(req, timeout=timeout) as svar:
        data = svar.read()
    tekst = data.decode("utf-8-sig")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', tekst, re.M)
    if not m:
        raise ValueError("Filen på GitHub ligner ikke Tommestokken (ingen VERSION).")
    ny = m.group(1)
    nyt = []
    for v, txt in re.findall(r'^\s*\("([\d.]+)",\s*"((?:[^"\\]|\\.)*)"\),?\s*$', tekst, re.M):
        if version_tal(v) > version_tal(VERSION):
            nyt.append((v, txt.replace("\\'", "'")))
    return ny, tekst, nyt


def installer_ny_version(tekst):
    """Lægger den nye programfil ind i stedet for den gamle (den gamle gemmes som .bak)."""
    compile(tekst, OPDATER_FIL, "exec")                  # stop hvis filen ikke er hel/gyldig
    sti = os.path.abspath(__file__)
    tmp = sti + ".ny"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(tekst)
    bak = sti + ".bak"
    try:
        shutil.copy2(sti, bak)
    except OSError:
        pass
    os.replace(tmp, sti)


class OmVindue(tk.Toplevel):
    """Fanen 'Om': version, hvem der har lavet programmet, hvad det kan og versionshistorik."""

    def __init__(self, app):
        super().__init__(app)
        F = FARVE
        self.title(f"Om {PROGRAM_NAVN}")
        self.configure(bg=F["panel"])
        self.resizable(False, False)
        self.transient(app)
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass

        top = tk.Frame(self, bg=F["header"])
        top.pack(fill="x")
        try:
            with Image.open(os.path.join(PROGRAM_MAPPE, "ikon.ico")) as ik:
                ik.size = max(ik.info.get("sizes", [(64, 64)]))
                self.logo = ImageTk.PhotoImage(ik.convert("RGBA").resize((64, 64), Image.LANCZOS))
            tk.Label(top, image=self.logo, bg=F["header"]).pack(side="left", padx=(22, 16), pady=18)
        except Exception:
            pass
        t = tk.Frame(top, bg=F["header"])
        t.pack(side="left", pady=18, padx=(0, 30))
        tk.Label(t, text=PROGRAM_NAVN, bg=F["header"], fg="white", font=(SKRIFT, 20, "bold")).pack(anchor="w")
        tk.Label(t, text=f"Version {VERSION}  ·  {VERSION_DATO}", bg=F["header"], fg=F["accent"],
                 font=(SKRIFT, 10)).pack(anchor="w")

        faner = ttk.Notebook(self)
        faner.pack(fill="both", expand=True, padx=16, pady=(14, 0))

        # --- Om ---
        om = tk.Frame(faner, bg=F["panel"], padx=18, pady=14)
        faner.add(om, text="  Om  ")
        for etiket, vaerdi in (("Lavet af", LAVET_AF), ("Til", FIRMA), ("Version", f"{VERSION} ({VERSION_DATO})"),
                               ("Udviklet med", "Claude fra Anthropic")):
            r = tk.Frame(om, bg=F["panel"])
            r.pack(anchor="w", fill="x", pady=2)
            tk.Label(r, text=etiket, bg=F["panel"], fg=F["daempet"], font=(SKRIFT, 10), width=13,
                     anchor="w").pack(side="left")
            tk.Label(r, text=vaerdi, bg=F["panel"], fg=F["tekst"], font=(SKRIFT, 10, "bold"),
                     anchor="w").pack(side="left")
        tk.Label(om, text="Programmet kan:", bg=F["panel"], fg=F["tekst"], font=(SKRIFT, 10, "bold"),
                 anchor="w").pack(anchor="w", pady=(14, 4))
        for linje in ("Finde de nyeste billeder og videoer – i dag, i går eller de seneste",
                      "Flytte og kopiere til faste mapper, sorteret i år og måned",
                      "Genkende personer på billederne",
                      "Tegne og skrive på billeder",
                      "Læse følgesedler og samle dem i én PDF pr. sag pr. måned",
                      "Søge i følgesedlerne efter leverandør, sag, dato og tekst"):
            tk.Label(om, text="•  " + linje, bg=F["panel"], fg=F["tekst"], font=(SKRIFT, 10),
                     anchor="w").pack(anchor="w")
        tk.Label(om, text="Alt kører på din egen computer – billeder og sedler sendes ingen steder hen.",
                 bg=F["panel"], fg=F["daempet"], font=(SKRIFT, 9), anchor="w").pack(anchor="w", pady=(12, 0))

        # --- Versionshistorik ---
        hist = tk.Frame(faner, bg=F["panel"], padx=10, pady=10)
        faner.add(hist, text="  Versionshistorik  ")
        txt = tk.Text(hist, width=70, height=16, wrap="word", relief="flat", bg=F["panel"], fg=F["tekst"],
                      font=(SKRIFT, 10), padx=8, pady=4)
        sb = ttk.Scrollbar(hist, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.tag_configure("v", font=(SKRIFT, 10, "bold"), foreground=F["valgt"])
        for v, tekst in VERSIONER:
            txt.insert("end", f"{v}   ", "v")
            txt.insert("end", tekst + "\n\n")
        txt.config(state="disabled")
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # --- Teknik / hjælp ---
        tek = tk.Frame(faner, bg=F["panel"], padx=18, pady=14)
        faner.add(tek, text="  Hjælp  ")
        for etiket, vaerdi in (("Indstillinger", KONFIG_MAPPE), ("Program", PROGRAM_MAPPE),
                               ("Python", sys.version.split()[0])):
            r = tk.Frame(tek, bg=F["panel"])
            r.pack(anchor="w", fill="x", pady=2)
            tk.Label(r, text=etiket, bg=F["panel"], fg=F["daempet"], font=(SKRIFT, 9), width=13,
                     anchor="w").pack(side="left")
            tk.Label(r, text=vaerdi, bg=F["panel"], fg=F["tekst"], font=(SKRIFT, 9), anchor="w",
                     wraplength=420, justify="left").pack(side="left")
        kn = tk.Frame(tek, bg=F["panel"])
        kn.pack(anchor="w", pady=(16, 0))
        ttk.Button(kn, text="Åbn mappen med indstillinger",
                   command=lambda: subprocess.Popen(["explorer", os.path.normpath(KONFIG_MAPPE)])).pack(side="left")
        ttk.Button(kn, text="Vis fejl-log", command=self.vis_log).pack(side="left", padx=8)
        tk.Label(tek, text="Hvis noget driller, så send fejl-loggen til den der vedligeholder programmet.",
                 bg=F["panel"], fg=F["daempet"], font=(SKRIFT, 9), anchor="w").pack(anchor="w", pady=(12, 0))

        bund = tk.Frame(self, bg=F["panel"])
        bund.pack(fill="x", padx=16, pady=14)
        ttk.Button(bund, text="Luk", style="Blaa.TButton", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())

    def vis_log(self):
        if os.path.exists(FEJL_LOG):
            try:
                os.startfile(FEJL_LOG)
            except Exception:
                subprocess.Popen(["notepad", FEJL_LOG])
        else:
            messagebox.showinfo("Ingen fejl", "Der er ikke registreret nogen fejl.", parent=self)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{PROGRAM_NAVN} {VERSION}")
        try:
            self.iconbitmap(os.path.join(PROGRAM_MAPPE, "ikon.ico"))
        except Exception:
            pass
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1280, sw - 40)}x{min(860, sh - 80)}")
        self.minsize(900, 560)

        self.ind = hent_indstillinger()
        self.resultater = []
        self.felter = {}        # sti -> (frame, billed-label)
        self.billeder = {}      # sti -> PhotoImage (skal gemmes, ellers forsvinder de)
        self.valgte = set()
        self.anker = None       # sidst klikkede billede (til Shift+klik)
        self.stop = False
        self.generation = 0
        self.mini_koe = queue.Queue()
        threading.Thread(target=self.mini_arbejder, daemon=True).start()

        F = FARVE
        anvend_tema(self)

        # --- topbjælke ---
        top = tk.Frame(self, bg=F["header"])
        top.pack(fill="x")
        try:
            with Image.open(os.path.join(PROGRAM_MAPPE, "ikon.ico")) as ik:
                ik.size = max(ik.info.get("sizes", [(64, 64)]))
                logo = ik.convert("RGBA").resize((38, 38), Image.LANCZOS)
            self.logo = ImageTk.PhotoImage(logo)
            tk.Label(top, image=self.logo, bg=F["header"]).pack(side="left", padx=(18, 12), pady=12)
        except Exception:
            tk.Frame(top, bg=F["header"], width=18).pack(side="left")
        titel = tk.Frame(top, bg=F["header"])
        titel.pack(side="left", pady=10)
        tk.Label(titel, text=PROGRAM_NAVN, bg=F["header"], fg="white",
                 font=(SKRIFT, 16, "bold")).pack(anchor="w")
        tk.Label(titel, text="Billeder, følgesedler og sager – samlet ét sted", bg=F["header"], fg="#a5a8d6",
                 font=(SKRIFT, 9)).pack(anchor="w")

        ttk.Button(top, text="Skift mappe…", style="Header.TButton",
                   command=self.vaelg_mappe).pack(side="right", padx=(8, 18))
        start_mappe = self.ind.get("mappe")
        if not start_mappe or not os.path.isdir(start_mappe):
            start_mappe = os.path.expanduser("~")
        self.mappe = tk.StringVar(value=start_mappe)
        self.mappe_vis = tk.StringVar()
        self.mappe.trace_add("write", lambda *a: self.mappe_vis.set("Søger i   " + self.kort_sti(self.mappe.get(), 48)))
        self.mappe_vis.set("Søger i   " + self.kort_sti(start_mappe, 48))
        sti_pille = ttk.Label(top, textvariable=self.mappe_vis, style="Pille.TLabel", cursor="hand2")
        sti_pille.pack(side="right")
        sti_pille.bind("<Button-1>", lambda e: self.vaelg_mappe())
        saet_tip(sti_pille, lambda: "Der søges i:\n" + self.mappe.get() + "\n\nKlik for at vælge en anden mappe")

        # lille animation: et billede flyver fra telefonen ned i en mappe
        self.anim_lbl = tk.Label(top, bg=F["header"], bd=0)
        self.anim_lbl.pack(side="left", expand=True)
        saet_tip(self.anim_lbl, "Sådan virker det: billederne fra telefonen\n"
                                "flyttes ind i mapper sorteret efter årstal › måned")
        self.anim_rammer, self.anim_nr = [], 0
        self.vis_anim = tk.BooleanVar(value=self.ind.get("animation", True))
        threading.Thread(target=self._byg_animation, daemon=True).start()

        # gul streg med mm-streger under topbjælken – som en tommestok
        self.tommestok = ImageTk.PhotoImage(tommestok_billede())
        tk.Label(self, image=self.tommestok, bd=0, anchor="w", bg=F["gul"], height=7).pack(fill="x")
        self.tips = Hjaelpetekster(self)
        self.bind_class("Toplevel", "<Map>", lambda e: (not isinstance(e.widget, str)) and
                        self.after_idle(tilpas_hjoerner, e.widget), add="+")
        self.after_idle(tilpas_hjoerner, self)

        # --- søgelinje ---
        bar = ttk.Frame(self, style="Panel.TFrame", padding=(18, 11))
        bar.pack(fill="x")
        ttk.Label(bar, text="VIS", style="Sektion.TLabel").pack(side="left", padx=(0, 10))
        segment = ttk.Frame(bar, style="Panel.TFrame")
        segment.pack(side="left")
        self.knap_idag = ttk.Button(segment, text="I dag", style="Segment.TButton",
                                    command=lambda: self.start("idag"))
        self.knap_igaar = ttk.Button(segment, text="I går", style="Segment.TButton",
                                     command=lambda: self.start("igaar"))
        self.knap_uge = ttk.Button(segment, text="Sidste uge", style="Segment.TButton",
                                   command=lambda: self.start("uge"))
        for k in (self.knap_idag, self.knap_igaar, self.knap_uge):
            k.config(width=-6)
            k.pack(side="left", padx=(0, 6))

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=14)
        ttk.Label(bar, text="SENESTE", style="Sektion.TLabel").pack(side="left", padx=(0, 8))
        self.antal = tk.IntVar(value=int(self.ind.get("antal", 20)))
        saet_tip(ttk.Spinbox(bar, from_=1, to=5000, textvariable=self.antal, width=5),
                 "Hvor mange af de nyeste billeder der skal vises").pack(side="left")
        self.knap_seneste = ttk.Button(bar, text="Vis", style="Segment.TButton", width=-4,
                                       command=lambda: self.start("seneste"))
        self.knap_seneste.pack(side="left", padx=(6, 8))
        saet_tip(self.knap_seneste, lambda: f"Vis de {self.antal.get()} nyeste billeder")
        self.periode_knapper = {"idag": self.knap_idag, "igaar": self.knap_igaar,
                                "uge": self.knap_uge, "seneste": self.knap_seneste}
        self.med_video = tk.BooleanVar(value=self.ind.get("med_video", True))
        stil = ttk.Style(self)
        stil.configure("Panel.TCheckbutton", background=FARVE["panel"], foreground=FARVE["tekst"])
        stil.map("Panel.TCheckbutton", background=[("active", FARVE["panel"])])
        ttk.Checkbutton(bar, text="Med videoer", variable=self.med_video, style="Panel.TCheckbutton",
                        command=self.gem).pack(side="left", padx=(6, 0))

        self.stop_knap = ttk.Button(bar, text="Stop", style="Fare.TButton",
                                    command=self.stop_soeg, state="disabled")
        self.stop_knap.pack(side="right")
        ttk.Button(bar, text="Søg i arkiv", style="Teal.TButton",
                   command=self.soeg_arkiv).pack(side="right", padx=(0, 10))

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=14)
        ttk.Label(bar, text="DATO", style="Sektion.TLabel").pack(side="left", padx=(0, 8))
        self.sortering = tk.StringVar(value=self.ind.get("sortering", "Taget"))
        if self.sortering.get() not in ("Taget", "Lagt ind"):
            self.sortering.set("Taget")
        sb_dato = ttk.Combobox(bar, textvariable=self.sortering, values=("Taget", "Lagt ind"),
                               state="readonly", width=8)
        sb_dato.pack(side="left")
        saet_tip(sb_dato, "Taget = den dag billedet blev taget\nLagt ind = da det kom på computeren")
        sb_dato.bind("<<ComboboxSelected>>", lambda e: self.gem())
        self.dato_cache = laes_json(DATO_CACHE, {})
        self.steder = Steder()

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=14)
        ttk.Label(bar, text="PERSON", style="Sektion.TLabel").pack(side="left", padx=(0, 8))
        self.person = tk.StringVar(value="Alle")
        self.person_boks = ttk.Combobox(bar, textvariable=self.person, state="readonly", width=14)
        self.person_boks.pack(side="left")
        saet_tip(self.person_boks, "Vis kun billeder, hvor denne person er med\n(personer læres under menuen Personer)")
        self.personer = laes_json(PERSON_FIL, {})
        self.ikke_personer = laes_json(IKKE_FIL, {})
        self.ikke_filer = laes_json(IKKE_FILER_FIL, {})
        self.aktiv_person = None
        self.foelsomhed = tk.StringVar(value=self.ind.get("foelsomhed", "Normal"))
        self.motor = None
        self.opdater_personliste()
        tk.Frame(self, bg=F["kant"], height=1).pack(fill="x")

        # --- statuslinje (nederst) ---
        statusbar = tk.Frame(self, bg=F["header"])
        statusbar.pack(side="bottom", fill="x")
        self.status = ttk.Label(statusbar, text="Klar.", style="Status.TLabel")
        self.status.pack(side="left")
        ttk.Label(statusbar, text="Klik: vælg   ·   Ctrl+klik: flere   ·   Shift+klik: fra–til   ·   "
                                  "Dobbeltklik: åbn   ·   Højreklik: flere muligheder", style="Status.TLabel").pack(side="right")

        # --- handlinger ---
        r3 = ttk.Frame(self, style="Panel.TFrame", padding=(18, 10))
        r3.pack(side="bottom", fill="x")
        tk.Frame(self, bg=F["kant"], height=1).pack(side="bottom", fill="x")

        def gruppe_skille():
            tk.Frame(r3, bg=F["kant"], width=1).pack(side="left", fill="y", padx=7, pady=4)

        def knap(tekst, cmd, stil="TButton", ekstra=(0, 3)):
            ttk.Button(r3, text=tekst, width=-4, style=stil, command=cmd).pack(side="left", padx=ekstra)
        knap("Åbn", self.aabn_billede)
        knap("Vis i mappe", self.vis_i_mappe)
        knap("Vælg alle", self.vaelg_alle)
        gruppe_skille()
        knap("Omdøb", self.omdoeb_billeder)
        knap("Kopi som JPG", self.kopi_som_jpg)
        knap("Tegn og skriv", self.tegn_paa, "Lilla.TButton")
        gruppe_skille()
        knap("Følgeseddel", self.sorter_foelgesedler, "Teal.TButton")
        knap("Søg sedler", self.soeg_foelgesedler)
        gruppe_skille()
        knap("Slet", self.slet_billeder, "Fare.TButton")

        self.kopi_menu = tk.Menu(self, tearoff=0, postcommand=lambda: self.byg_menu(self.kopi_menu, flyt=False))
        ttk.Menubutton(r3, text="Kopiér til mappe", menu=self.kopi_menu,
                       style="Groen.TMenubutton").pack(side="right")
        self.flyt_menu = tk.Menu(self, tearoff=0, postcommand=lambda: self.byg_menu(self.flyt_menu, flyt=True))
        ttk.Menubutton(r3, text="Flyt til mappe", menu=self.flyt_menu,
                       style="Orange.TMenubutton").pack(side="right", padx=8)
        self.valgt_tal = ttk.Label(r3, text="", style="Panel.TLabel")
        self.valgt_tal.pack(side="right", padx=10)
        self.bind_all("<Control-a>", lambda e: self.vaelg_alle())
        self.bind("<Delete>", self.delete_tast)
        self.bind("<F2>", lambda e: self.omdoeb_billeder())

        # --- runde kort til billederne ---
        kb, kh = MINI + 16, MINI + 98
        self.kort_billeder = {
            "": ImageTk.PhotoImage(_rund_pil(kb, kh, 14, "white", F["kant"], 1.0, skygge=3)),
            "hover": ImageTk.PhotoImage(_rund_pil(kb, kh, 14, "white", "#a5a8f7", 1.6, skygge=4)),
            "valgt": ImageTk.PhotoImage(_rund_pil(kb, kh, 14, "white", F["accent"], 3.0, skygge=4)),
        }
        fl = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
        dfl = ImageDraw.Draw(fl)
        dfl.ellipse((0, 0, 95, 95), fill=F["accent"])
        dfl.line([(26, 50), (42, 66), (70, 34)], fill="white", width=10, joint="curve")
        self.flueben = ImageTk.PhotoImage(fl.resize((24, 24), Image.LANCZOS))

        # --- gitter med miniaturer ---
        ramme = ttk.Frame(self, padding=(12, 10, 4, 0))
        ramme.pack(fill="both", expand=True)
        self.baggrund = F["bg"]
        self.canvas = tk.Canvas(ramme, bg=self.baggrund, highlightthickness=0)
        sb = ttk.Scrollbar(ramme, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.gitter = tk.Frame(self.canvas, bg=self.baggrund)
        self.gitter_id = self.canvas.create_window((0, 0), window=self.gitter, anchor="nw")
        self.gitter.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self.ny_bredde)
        self.bind_all("<MouseWheel>", self.hjul)
        self.kolonner = 1
        self.vis_tom("Vælg  I dag,  I går,  Sidste uge  eller  Seneste  for at se dine billeder.")

        # --- menulinje ---
        menulinje = tk.Menu(self)
        mm = tk.Menu(menulinje, tearoff=0)
        mm.add_command(label="Mine mapper…", command=self.administrer_mapper)
        mm.add_command(label="Mapper der springes over…", command=self.administrer_spring_over)
        mm.add_checkbutton(label="Vis animation i toppen", variable=self.vis_anim,
                           command=lambda: (self.gem(), self._anim_trin()))
        self.stednavne_var = tk.BooleanVar(value=bool(self.ind.get("stednavne")))
        mm.add_checkbutton(label="Vis stednavne fra GPS (slås op hos OpenStreetMap)", variable=self.stednavne_var,
                           command=lambda: (self.ind.__setitem__("stednavne", bool(self.stednavne_var.get())), self.gem()))
        self.slet_tomme = tk.BooleanVar(value=self.ind.get("slet_tomme", True))
        mm.add_checkbutton(label="Slet mapper der bliver tomme efter flyt/slet", variable=self.slet_tomme,
                           command=lambda: (self.ind.__setitem__("slet_tomme", bool(self.slet_tomme.get())), self.gem()))
        mm.add_separator()
        self.brug_maaneder = tk.BooleanVar(value=self.ind.get("maanedsmapper", True))
        mm.add_checkbutton(label="Læg billeder i årstal- og månedsmapper (fx 2026 › oktober)",
                           variable=self.brug_maaneder, command=self.gem)
        mm.add_command(label="Ret gamle månedsmapper i en mappe (2026 oktober → 2026 › oktober)…",
                       command=self.ret_gamle_maaneder)
        self.spoerg_navn = tk.BooleanVar(value=self.ind.get("spoerg_navn", True))
        mm.add_checkbutton(label="Spørg om nyt navn ved flyt/kopiér (Navn 1, 2, 3 …)",
                           variable=self.spoerg_navn, command=self.gem)
        mm.add_separator()
        self.vis_dubletter = tk.BooleanVar(value=self.ind.get("vis_dubletter", False))
        self.skjulte_dubletter = []
        mm.add_checkbutton(label="Vis dubletter (samme billede to gange)", variable=self.vis_dubletter,
                           command=self.gem)
        mm.add_command(label="Læg skjulte dubletter i papirkurven…", command=self.slet_dubletter)
        menulinje.add_cascade(label="Mapper", menu=mm)
        pm = tk.Menu(menulinje, tearoff=0)
        pm.add_command(label="Personer…", command=self.administrer_personer)
        pm.add_command(label="Lær en person at kende fra et billede…", command=self.laer_fra_fil)
        pm.add_separator()
        fm = tk.Menu(pm, tearoff=0)
        for navn_, forkl in (("Streng", "færre fejl, men overser flere"), ("Normal", "anbefalet"),
                             ("Løs", "finder flere, men tager oftere fejl")):
            fm.add_radiobutton(label=f"{navn_}  –  {forkl}", value=navn_, variable=self.foelsomhed,
                               command=self.gem)
        pm.add_cascade(label="Følsomhed ved søgning", menu=fm)
        menulinje.add_cascade(label="Personer", menu=pm)
        fm2 = tk.Menu(menulinje, tearoff=0)
        fm2.add_command(label="Sortér de valgte billeder som følgesedler…", command=self.sorter_foelgesedler)
        fm2.add_command(label="Sortér følgesedler fra filer (billeder og PDF)…",
                        command=lambda: self.sorter_foelgesedler(fra_filer=True))
        fm2.add_separator()
        fm2.add_command(label="Vælg mappe til følgesedler…", command=lambda: self.foelge_maal(spoerg=True))
        fm2.add_command(label="Leverandører…", command=self.administrer_leverandoerer)
        fm2.add_separator()
        fm2.add_command(label="Søg i følgesedler…", command=self.soeg_foelgesedler)
        fm2.add_command(label="Sidste nye sedler…", command=lambda: self.soeg_foelgesedler("nye"))
        menulinje.add_cascade(label="Følgesedler", menu=fm2)
        am = tk.Menu(menulinje, tearoff=0)
        am.add_command(label="Søg i arkivet…", command=self.soeg_arkiv)
        am.add_command(label="Vælg arkivmappe…", command=lambda: self.arkiv_mappe(spoerg=True))
        menulinje.add_cascade(label="Arkiv", menu=am)
        menulinje.add_command(label="Opdater", command=self.opdater)
        menulinje.add_command(label="Om", command=lambda: OmVindue(self))
        self.config(menu=menulinje)

        self.protocol("WM_DELETE_WINDOW", self.luk)
        self.after(1500, self.ret_maaneder_i_faste)
        self.after(6000, self.tjek_opdatering_stille)
        self.after(3000, self.auto_register)

    # ---------- automatisk følgeseddel-register ----------
    def auto_register(self):
        """Opdaterer følgeseddel-registret i baggrunden ved start og derefter hvert kvarter."""
        self.after(AUTO_REGISTER_MS, self.auto_register)
        rod = self.ind.get("foelge_mappe", "")
        if not rod or not os.path.isdir(rod):
            return                                    # ingen mappe valgt endnu – spørg ikke
        if not REGISTER_LAAS.acquire(blocking=False):
            return                                    # er allerede i gang
        levs = list(self.ind.get("leverandoerer", []))
        ign = list(self.ind.get("lev_ignorer", []))
        cifre = int(self.ind.get("sag_cifre", 5))

        def arbejd():
            try:
                nye, fjernet, i_alt = opdater_register_baggrund(rod, levs, ign, cifre)
            except Exception as e:
                log_fejl(f"Auto-register: {e}")
                return
            finally:
                REGISTER_LAAS.release()
            try:
                self.after(0, self._auto_register_faerdig, nye, fjernet, i_alt)
            except Exception:
                pass                                  # programmet er lukket imens

        threading.Thread(target=arbejd, daemon=True).start()

    def _auto_register_faerdig(self, nye, fjernet, i_alt):
        if not (nye or fjernet):
            return
        kl = datetime.datetime.now().strftime("%H:%M")
        dele = []
        if nye:
            dele.append(f"{nye} ny(e)/ændrede")
        if fjernet:
            dele.append(f"{fjernet} fjernet")
        self.status.config(text=f"✓ Følgeseddel-registret er opdateret kl. {kl} ({', '.join(dele)} – {i_alt} filer i alt).")
        for v in getattr(self, "foelge_soeg_vinduer", []):
            v.genindlaes()

    # ---------- opdatering ----------
    def tjek_opdatering_stille(self):
        """Én gang om dagen: kig efter en ny version i baggrunden og skriv det i statuslinjen."""
        idag = datetime.date.today().isoformat()
        if self.ind.get("sidst_tjekket_opdatering") == idag:
            return

        def arbejd():
            try:
                ny, _, _ = hent_ny_version(timeout=10)
            except Exception:
                return
            self.ind["sidst_tjekket_opdatering"] = idag
            if version_tal(ny) > version_tal(VERSION):
                self.after(0, lambda: self.status.config(
                    text=f"⬆ Version {ny} er klar – tryk 'Opdater' i menulinjen."))
        threading.Thread(target=arbejd, daemon=True).start()

    def opdater(self):
        if getattr(sys, "frozen", False):
            messagebox.showinfo("Opdater", "Du kører .exe-udgaven. Hent den nye installation, kør Installer.bat "
                                "og derefter Lav_exe.bat.", parent=self)
            return
        self.config(cursor="watch")
        self.status.config(text="Leder efter en ny version på GitHub …")
        self.update()
        try:
            ny, tekst, nyt = hent_ny_version()
        except Exception as e:
            self.config(cursor="")
            self.status.config(text="Kunne ikke hente opdateringen.")
            messagebox.showwarning("Opdater", "Kunne ikke hente den nyeste version fra GitHub.\n\n"
                                   f"Er du på internettet?\n\n({e})", parent=self)
            return
        self.config(cursor="")
        self.ind["sidst_tjekket_opdatering"] = datetime.date.today().isoformat()
        if version_tal(ny) <= version_tal(VERSION):
            self.status.config(text=f"✓ Du har den nyeste version ({VERSION}).")
            messagebox.showinfo("Opdater", f"Du har allerede den nyeste version.\n\nVersion {VERSION}", parent=self)
            return
        punkter = "\n\n".join(f"• {v}: {t}" for v, t in nyt[:6]) or "(ingen beskrivelse)"
        if not messagebox.askyesno("Ny version", f"Version {ny} er klar (du har {VERSION}).\n\nNyt:\n\n{punkter}"
                                   "\n\nVil du opdatere nu? Programmet starter forfra bagefter.", parent=self):
            return
        try:
            installer_ny_version(tekst)
        except Exception as e:
            log_fejl(f"Opdater: {e}")
            messagebox.showerror("Opdater", f"Opdateringen kunne ikke installeres – den gamle version er "
                                 f"ikke rørt.\n\n{e}", parent=self)
            return
        try:
            self.gem()
            if self.motor:
                self.motor.gem()
        except Exception:
            pass
        messagebox.showinfo("Opdater", f"Version {ny} er installeret. Programmet starter nu forfra.", parent=self)
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=os.path.dirname(os.path.abspath(__file__)))
        except Exception as e:
            messagebox.showinfo("Opdater", f"Start programmet igen selv.\n\n({e})", parent=self)
        self.destroy()

    # ---------- gamle månedsmapper '2026 oktober' -> '2026\\oktober' ----------
    def ret_maaneder_i_faste(self):
        """Ved start: lav gamle månedsmapper om i de faste mapper (i baggrunden)."""
        mapper = [m["sti"] for m in self.maalmapper() if os.path.isdir(m["sti"])]
        if not mapper:
            return

        def arbejd():
            antal, fejl = 0, []
            for m in mapper:
                a, f = omlaeg_maanedsmapper(m)
                antal, fejl = antal + a, fejl + f
            for f in fejl:
                log_fejl(f"Omlæg månedsmappe: {f}")
            if antal:
                self.after(0, lambda: self.status.config(
                    text=f"{antal} gammel/gamle månedsmappe(r) lavet om til årstal › måned"
                         + (f" – {len(fejl)} fil(er) kunne ikke flyttes (se fejl.log)" if fejl else "") + "."))
        threading.Thread(target=arbejd, daemon=True).start()

    def ret_gamle_maaneder(self):
        mappe = filedialog.askdirectory(title="Vælg mappen med de gamle månedsmapper (fx dit arkiv)")
        if not mappe:
            return
        mappe = os.path.normpath(mappe)
        self.config(cursor="watch")
        self.update()
        try:
            antal, fejl = omlaeg_maanedsmapper(mappe)
        finally:
            self.config(cursor="")
        for f in fejl:
            log_fejl(f"Omlæg månedsmappe: {f}")
        tekst = (f"{antal} månedsmappe(r) er lavet om, så de ligger under årstallet (fx 2026 › oktober)."
                 if antal else "Der var ingen gamle månedsmapper (som '2026 oktober') i den mappe.")
        if fejl:
            tekst += f"\n\n{len(fejl)} fil(er) kunne ikke flyttes – de ligger stadig i den gamle mappe."
        messagebox.showinfo("Månedsmapper", tekst)

    # ---------- animation i topbjælken ----------
    def _byg_animation(self):
        try:
            rammer = lav_animation(FARVE["header"])
        except Exception as e:
            log_fejl(f"Animation: {e}")
            return
        try:
            self.after(0, self._animation_klar, rammer)
        except RuntimeError:
            pass

    def _animation_klar(self, rammer):
        self.anim_rammer = [ImageTk.PhotoImage(r) for r in rammer]
        self.anim_nr = 0
        self._anim_trin()

    def _anim_trin(self):
        if getattr(self, "_anim_job", None):
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None
        if not self.anim_rammer:
            return
        if not self.vis_anim.get():
            self.anim_lbl.config(image=self.anim_rammer[40])     # stillbillede: billedet midt i luften
            return
        self.anim_lbl.config(image=self.anim_rammer[self.anim_nr])
        self.anim_nr = (self.anim_nr + 1) % len(self.anim_rammer)
        pause = 1600 if self.anim_nr == 0 else 33
        self._anim_job = self.after(pause, self._anim_trin)

    @staticmethod
    def kort_sti(sti, maks=70):
        return sti if len(sti) <= maks else "…" + sti[-(maks - 1):]

    def vis_tom(self, tekst):
        for w in self.gitter.winfo_children():
            w.destroy()
        # kolonnerne fra billedgitteret må ikke klemme teksten (så blev den skåret af i begge sider)
        for k in range(60):
            self.gitter.grid_columnconfigure(k, weight=0, uniform="")
        tom = tk.Frame(self.gitter, bg=self.baggrund)
        tom.grid(row=0, column=0, padx=48, pady=110, sticky="w")
        tk.Frame(tom, bg=FARVE["accent"], width=48, height=4).pack(anchor="w", pady=(0, 14))
        tk.Label(tom, text=tekst, bg=self.baggrund, fg=FARVE["daempet"], font=(SKRIFT, 12),
                 justify="left", anchor="w", wraplength=700).pack(anchor="w")

    # ---------- indstillinger ----------
    def gem(self):
        try:
            antal = int(self.antal.get())
        except (tk.TclError, ValueError):
            antal = 20
        gem_indstillinger({"mappe": self.mappe.get(), "antal": antal,
                           "maalmapper": self.maalmapper(),
                           "maanedsmapper": bool(self.brug_maaneder.get()),
                           "med_video": bool(self.med_video.get()),
                           "sortering": self.sortering.get(),
                           "foelsomhed": self.foelsomhed.get(),
                           "vis_dubletter": bool(self.vis_dubletter.get()),
                           "spoerg_navn": bool(self.spoerg_navn.get()),
                           "sidste_navn": self.ind.get("sidste_navn", ""),
                           "navne_historik": self.ind.get("navne_historik", []),
                           "kunder": self.ind.get("kunder", []),
                           "sted_kunde": self.ind.get("sted_kunde", {}),
                           "spring_over": self.ind.get("spring_over", []),
                           "slet_tomme": self.ind.get("slet_tomme", True),
                           "stednavne": self.ind.get("stednavne"),
                           "animation": bool(self.vis_anim.get()),
                           "arkiv_mappe": self.ind.get("arkiv_mappe"),
                           "arkiv_sortering": self.ind.get("arkiv_sortering", "dato"),
                           "arkiv_faldende": self.ind.get("arkiv_faldende", True),
                           "soeg_sortering": self.ind.get("soeg_sortering", "dato"),
                           "soeg_faldende": self.ind.get("soeg_faldende", True),
                           "foelge_mappe": self.ind.get("foelge_mappe", ""),
                           "foelge_flyt": self.ind.get("foelge_flyt", True),
                           "foelge_pdf": self.ind.get("foelge_pdf", True),
                           "leverandoerer": self.ind.get("leverandoerer", []),
                           "lev_ignorer": self.ind.get("lev_ignorer", []),
                           "sag_cifre": self.ind.get("sag_cifre", 5)})

    def maalmapper(self):
        return self.ind.setdefault("maalmapper", [])

    def luk(self):
        self.gem()
        if self.motor:
            self.motor.gem()
        self.destroy()

    def vaelg_mappe(self):
        m = filedialog.askdirectory(title="Vælg mappe at søge i", initialdir=self.mappe.get())
        if m:
            self.mappe.set(os.path.normpath(m))
            self.gem()

    # ---------- søgning ----------
    def start(self, tilstand):
        mappe = self.mappe.get()
        if not os.path.isdir(mappe):
            messagebox.showerror("Fejl", "Mappen findes ikke.")
            return
        try:
            antal = max(1, int(self.antal.get()))
        except (tk.TclError, ValueError):
            messagebox.showerror("Fejl", "Skriv et helt tal i antal.")
            return
        self.gem()

        idag = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()
        if tilstand == "idag":
            fra, til, maks, navn = idag, None, MAKS_DAG, "i dag"
        elif tilstand == "igaar":
            igaar = datetime.datetime.combine(datetime.date.today() - datetime.timedelta(days=1),
                                              datetime.time()).timestamp()
            fra, til, maks, navn = igaar, idag, MAKS_DAG, "i går"
        elif tilstand == "uge":
            uge = datetime.datetime.combine(datetime.date.today() - datetime.timedelta(days=6),
                                            datetime.time()).timestamp()
            fra, til, maks, navn = uge, None, MAKS_DAG * 7, "den sidste uge"
        else:
            fra, til, maks, navn = None, None, antal, f"de {antal} nyeste"

        person = self.person.get()
        eksempler = None
        if person and person != "Alle":
            if not self.personer.get(person) or not self.hent_motor():
                return
            eksempler = person_model(self.personer, self.ikke_personer, person,
                                     FOELSOMHED.get(self.foelsomhed.get(), FOELSOMHED["Normal"]),
                                     self.ikke_filer.get(person, []))
            navn += f" med {person}"
        self.aktiv_person = person if eksempler is not None else None

        self.stop = False
        self.generation += 1
        self.ryd()
        for t, k in self.periode_knapper.items():
            k.config(state="disabled", style="SegmentAktiv.TButton" if t == tilstand else "Segment.TButton")
        self.stop_knap.config(state="normal")
        threading.Thread(target=self.soeg,
                         args=(mappe, fra, til, maks, navn, self.generation, person, eksempler,
                               BILLEDTYPER + VIDEOTYPER if self.med_video.get() and eksempler is None
                               else BILLEDTYPER,
                               self.sortering.get() == "Taget", bool(self.vis_dubletter.get()),
                               frozenset(os.path.normcase(os.path.abspath(m)) for m in self.ind.get("spring_over", []))),
                         daemon=True).start()

    def stop_soeg(self):
        self.stop = True

    def soeg(self, mappe, fra, til, maks, navn, gen, person=None, eksempler=None,
             typer=BILLEDTYPER, efter_taget=True, vis_dubletter=False, udeluk=frozenset()):
        kandidater = []
        sidst = time.time()
        for rod, mapper, filer in os.walk(mappe):
            if self.stop:
                break
            mapper[:] = [d for d in mapper if d.lower() not in SPRING_OVER and not d.startswith(".")
                         and os.path.normcase(os.path.abspath(os.path.join(rod, d))) not in udeluk]
            for n in filer:
                if not n.lower().endswith(typer):
                    continue
                sti = os.path.join(rod, n)
                try:
                    st = os.stat(sti)
                except OSError:
                    continue
                if st.st_size < 20 * 1024:   # spring ikoner og små grafikfiler over
                    continue
                t = tilfoejet_tid(st)
                # Et billede kan ikke være taget efter det kom på computeren, så for
                # "i dag"/"i går" behøver vi kun se på filer lagt ind siden starten af perioden.
                if fra is not None and t < fra:
                    continue
                if not efter_taget and til is not None and t >= til:
                    continue
                kandidater.append((t, sti, st))
            if time.time() - sidst > 0.3:
                sidst = time.time()
                self.after(0, self.status.config, {"text": f"Søger… {len(kandidater)} fundet ({rod})"})

        if efter_taget:
            nye = 0
            for i, (t, sti, st) in enumerate(kandidater):
                if self.stop:
                    break
                tid, _, _, ny = self.taget_med_cache(sti, st)
                nye += ny
                kandidater[i] = (tid, sti, st)
                if time.time() - sidst > 0.3:
                    sidst = time.time()
                    self.after(0, self.status.config,
                               {"text": f"Læser hvornår billederne er taget… {i + 1} af {len(kandidater)}"})
            if nye:
                skriv_json(DATO_CACHE, self.dato_cache)

        fundet = [(t, sti, st.st_size) for t, sti, st in kandidater
                  if (fra is None or t >= fra) and (til is None or t < til)]
        skjulte = []
        if not vis_dubletter:
            self.after(0, self.status.config, {"text": "Leder efter dubletter…"})
            fundet, skjulte = find_dubletter(fundet)
        self.skjulte_dubletter = [r[1] for r in skjulte]
        talt = len(fundet)
        fundet.sort(reverse=True)
        if eksempler is not None:
            fundet, talt = self.filtrer_person(fundet, maks, person, eksempler), None
        navn += ", efter hvornår de er taget" if efter_taget else ", efter hvornår de er lagt ind"
        vist = fundet[:maks]
        # optagelsesdatoen til visning under hvert billede (også når der sorteres efter 'Lagt ind')
        info, nye = {}, 0
        for _, sti, _ in vist:
            try:
                ts, kilde, gps, ny = self.taget_med_cache(sti, os.stat(sti))
                info[sti] = (ts, kilde, gps)
                nye += ny
            except OSError:
                pass
        if nye:
            skriv_json(DATO_CACHE, self.dato_cache)
        self.taget = info
        self.after(0, self.vis, vist, talt, navn, gen)

    def taget_med_cache(self, sti, st):
        """(tid, kilde, gps, 1 hvis ny læsning). Gemte datoer der kun var filens dato, fordi filen lå i skyen,
        læses igen, når filen er hentet ned."""
        noegle = os.path.normcase(sti)
        c = self.dato_cache.get(noegle)
        i_skyen = bool(getattr(st, "st_file_attributes", 0) & I_SKYEN)
        if c and len(c) >= 5 and c[0] == st.st_mtime and not (c[3] and not i_skyen and c[2] in ("fil", "navn")):
            return c[1], c[2], (tuple(c[4]) if c[4] else None), 0
        tid, kilde, gps = taget_info_gps(sti, st)
        self.dato_cache[noegle] = [st.st_mtime, tid, kilde, i_skyen, list(gps) if gps else None]
        return tid, kilde, gps, 1

    def filtrer_person(self, fundet, maks, person, eksempler):
        med = []
        sidst = 0
        for i, r in enumerate(fundet, 1):
            if self.stop or len(med) >= maks:
                break
            if os.path.normcase(r[1]) in eksempler["ikke_filer"]:
                continue
            if person_score(self.motor.ansigter_i(r[1]), eksempler) is not None:
                med.append(r)
            if time.time() - sidst > 0.25:
                sidst = time.time()
                self.after(0, self.status.config, {"text": f"Leder efter {person}… "
                           f"{i} af {len(fundet)} billeder gennemset – {len(med)} fundet"})
        self.motor.gem()
        return med

    # ---------- visning ----------
    def ryd(self):
        for w in self.gitter.winfo_children():
            w.destroy()
        self.felter.clear()
        self.billeder.clear()
        self.valgte.clear()
        self.anker = None
        self.resultater = []
        self.canvas.yview_moveto(0)
        self.opdater_valgt_tal()

    def vis(self, resultater, talt, navn, gen):
        for k in (self.knap_idag, self.knap_igaar, self.knap_uge, self.knap_seneste):
            k.config(state="normal")
        self.stop_knap.config(state="disabled")
        if gen != self.generation:
            return
        self.resultater = resultater
        if not resultater:
            self.status.config(text=f"Ingen billeder fundet {navn}.")
            self.vis_tom(f"Ingen billeder fundet {navn}.")
            return
        nv = sum(1 for r in resultater if er_video(r[1]))
        hvad = f"{len(resultater) - nv} billede(r) og {nv} video(er)" if nv else f"{len(resultater)} billede(r)"
        tekst = f"Viser {hvad} – {navn}."
        if talt is not None and len(resultater) < talt:
            tekst = f"Viser {hvad} (de nyeste af {talt}) – {navn}."
        if self.stop:
            tekst += " (søgningen blev stoppet før tid)"
        if self.skjulte_dubletter:
            tekst += f"  ·  {len(self.skjulte_dubletter)} dublet(ter) skjult – se menuen Mapper"
        self.status.config(text=tekst)

        F = FARVE
        for i, (tid, sti, storrelse) in enumerate(resultater):
            f = tk.Frame(self.gitter, bg=self.baggrund, width=MINI + 16, height=MINI + 98,
                         highlightthickness=0, cursor="hand2")
            f.grid_propagate(False)
            f.pack_propagate(False)
            kort_bg = tk.Label(f, image=self.kort_billeder[""], bg=self.baggrund, bd=0)
            kort_bg.place(x=0, y=0)
            billede = tk.Label(f, text="Indlæser…", bg="white", fg="#a5a8d6", font=(SKRIFT, 9))
            billede.place(x=6, y=6, width=MINI, height=MINI)
            ts, kilde, gps = getattr(self, "taget", {}).get(sti, (tid, "fil", None))
            dato = ("Fil-dato " if kilde == "fil" else "Taget ") + time.strftime("%d-%m-%Y %H:%M", time.localtime(ts))
            navn_lbl = tk.Label(f, text=os.path.basename(sti), bg="white", fg=F["tekst"],
                                font=(SKRIFT, 10, "bold"), anchor="w")
            navn_lbl.place(x=8, y=MINI + 12, width=MINI - 26)
            tk.Label(f, text=f"{dato}  ·  {str_storrelse(storrelse)}", bg="white", fg=F["daempet"],
                     font=(SKRIFT, 8), anchor="w").place(x=8, y=MINI + 33, width=MINI - 4)
            mappe_lbl = tk.Label(f, text="Mappe: " + self.vis_mappe(sti), bg="white", fg=F["link"],
                                 font=(SKRIFT, 8, "underline"), anchor="w", cursor="hand2")
            mappe_lbl.place(x=8, y=MINI + 52, width=MINI - 4)
            maerke = tk.Label(f, image=self.flueben, bg="white", bd=0)
            for w in (f, *f.winfo_children()):
                w.bind("<Button-1>", lambda e, s=sti: self.klik(s, e))
                w.bind("<Double-1>", lambda e, s=sti: self.aabn(s))
                w.bind("<Button-3>", lambda e, s=sti: self.hoejreklik(s, e))
                w.bind("<Enter>", lambda e, s=sti: self.marker(s, hover=True))
                w.bind("<Leave>", lambda e, s=sti: self.marker(s, hover=False))
            sted_lbl = tk.Label(f, text="", bg="white", fg=F["sted"], font=(SKRIFT, 8, "underline"), anchor="w",
                                cursor="hand2")
            sted_lbl.place(x=8, y=MINI + 71, width=MINI - 4)
            for ev in ("<Button-3>", "<Enter>", "<Leave>"):
                sted_lbl.bind(ev, {"<Button-3>": lambda e, s=sti: self.hoejreklik(s, e),
                                   "<Enter>": lambda e, s=sti: self.marker(s, hover=True),
                                   "<Leave>": lambda e, s=sti: self.marker(s, hover=False)}[ev])
            if gps:
                sted_lbl.config(text="Sted: " + self.steder.tekst(gps))
                sted_lbl.bind("<Button-1>", lambda e, g=gps: (aabn_kort(g), "break")[1])
            # klik på den blå mappe -> åbn mappen i Stifinder med billedet markeret
            mappe_lbl.bind("<Button-1>", lambda e, s=sti: (self.aabn_mappe(s), "break")[1])
            mappe_lbl.bind("<Double-1>", lambda e: "break")
            sted_lbl.bind("<Double-1>", lambda e: "break")
            for lbl, farve in ((mappe_lbl, F["link"]), (sted_lbl, F["sted"])):
                lbl.bind("<Enter>", lambda e, l=lbl, s=sti: (l.config(fg="#0f172a"), self.marker(s, hover=True)), add="+")
                lbl.bind("<Leave>", lambda e, l=lbl, c=farve, s=sti: (l.config(fg=c), self.marker(s, hover=False)), add="+")
            saet_tip(billede, "Klik: vælg   ·   Ctrl+klik: vælg flere   ·   Shift+klik: fra–til\n"
                              "Dobbeltklik: åbn   ·   Højreklik: alle muligheder")
            saet_tip(kort_bg, billede._tip)
            saet_tip(navn_lbl, lambda s=sti: s)
            saet_tip(mappe_lbl, lambda s=sti: "Klik for at åbne mappen i Stifinder\n" + os.path.dirname(s))
            saet_tip(sted_lbl, lambda: "Klik for at se stedet på Google Maps")
            self.felter[sti] = (f, billede, maerke, navn_lbl, sted_lbl, kort_bg)
            self.mini_koe.put((gen, sti))
        self.placer()
        self.slaa_steder_op(resultater, gen)

    # ---------- GPS / sted ----------
    def gps_for(self, sti):
        return (getattr(self, "taget", {}).get(sti) or (0, "", None))[2]

    def slaa_steder_op(self, resultater, gen):
        """Stednavne til billederne med GPS (spørger første gang om lov til at bruge internettet)."""
        med_gps = [(s_, self.gps_for(s_)) for _, s_, _ in resultater if self.gps_for(s_)]
        if not med_gps:
            return
        if self.ind.get("stednavne") is None:
            svar = messagebox.askyesno(
                "Vis stednavne?",
                "Nogle af billederne har GPS-koordinater fra telefonen.\n\n"
                "Vil du have vist et stednavn (fx 'Hvileholmsvej 13, 5550 Langeskov') i stedet for tal?\n\n"
                "Så sendes koordinaterne – ikke billederne – til OpenStreetMap for at finde adressen. "
                "Adresserne huskes, så det samme sted kun slås op én gang.\n\n"
                "Du kan ændre det under Mapper.")
            self.ind["stednavne"] = bool(svar)
            self.stednavne_var.set(bool(svar))
            self.gem()
        if not self.ind.get("stednavne"):
            return
        for sti, gps in med_gps:
            self.steder.slaa_op(gps, lambda navn, s_=sti, g=gen: self.after(0, self.saet_sted, s_, navn, g))

    def saet_sted(self, sti, navn, gen):
        if gen != self.generation or sti not in self.felter or not navn:
            return
        self.felter[sti][4].config(text="Sted: " + navn)

    def ny_bredde(self, e):
        self.canvas.itemconfigure(self.gitter_id, width=e.width)
        kol = max(1, (e.width - 4) // (MINI + 32))
        if kol != self.kolonner:
            self.kolonner = kol
            self.placer()

    def placer(self):
        if not self.felter:          # der vises en tekst i stedet for billeder – rør ikke kolonnerne
            return
        for k in range(60):
            self.gitter.grid_columnconfigure(k, weight=1 if k < self.kolonner else 0,
                                             uniform="kort" if k < self.kolonner else "")
        for i, (_, sti, _) in enumerate(self.resultater):
            if sti in self.felter:
                self.felter[sti][0].grid(row=i // self.kolonner, column=i % self.kolonner, padx=7, pady=7)

    # ---------- miniaturer ----------
    def mini_arbejder(self):
        while True:
            gen, sti = self.mini_koe.get()
            if gen != self.generation:
                continue
            try:
                img = lav_miniature(sti)
                fejl = None
            except Exception:
                img, fejl = None, os.path.splitext(sti)[1].upper().lstrip(".") + "\n(kan ikke vises)"
            try:
                self.after(0, self.saet_miniature, gen, sti, img, fejl)
            except RuntimeError:
                return

    def saet_miniature(self, gen, sti, img, fejl):
        if gen != self.generation or sti not in self.felter:
            return
        lbl = self.felter[sti][1]
        if img is None:
            lbl.config(text=fejl)
            return
        try:
            img = rund_hjoerner(img, 10)
        except Exception:
            pass
        foto = ImageTk.PhotoImage(img)
        self.billeder[sti] = foto
        lbl.config(image=foto, text="")

    # ---------- valg og handlinger ----------
    def hjul(self, e):
        """Rul billedoversigten – men kun når musen står over den (ikke i menuer, lister og andre vinduer)."""
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        while w is not None and w is not self.canvas:
            w = w.master
        if w is self.canvas:
            self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def vis_mappe(self, sti, maks=34):
        """Mappen billedet ligger i, i forhold til søgemappen (fx 'Camera Roll\\2026\\09')."""
        mappe = os.path.dirname(sti)
        try:
            rel = os.path.relpath(mappe, self.mappe.get())
        except ValueError:
            rel = mappe
        if rel == "." or rel.startswith(".."):
            rel = os.path.basename(mappe) or mappe
        return rel if len(rel) <= maks else "…" + rel[-(maks - 1):]

    @staticmethod
    def mappenavn(sti):
        """Nærmeste mappenavn der ikke kun er tal/år/måned (2026, 09, oktober) – bruges som navneforslag."""
        maaneder = {m.lower() for m in MAANEDER}
        mappe = os.path.dirname(sti)
        while mappe and os.path.dirname(mappe) != mappe:
            navn = os.path.basename(mappe)
            rent = re.sub(r"\d{4}", "", navn.lower()).strip(" -_")
            if navn and not re.fullmatch(r"[\d\s\-_.]+", navn) and rent not in maaneder:
                return navn
            mappe = os.path.dirname(mappe)
        return ""

    # ---------- tomme mapper ----------
    SKRALD = SKRALD

    def ryd_tomme_mapper(self, filer):
        """Sletter mapper der er blevet tomme efter flyt/slet – også tomme mapper ovenover.
        Kun inde i søgemappen, og aldrig søgemappen selv, faste mapper eller følgeseddel-mappen."""
        if not self.ind.get("slet_tomme", True):
            return 0
        rod = os.path.normcase(os.path.abspath(self.mappe.get()))
        beskyt = {rod} | {os.path.normcase(os.path.abspath(m["sti"])) for m in self.maalmapper()}
        if self.ind.get("foelge_mappe"):
            beskyt.add(os.path.normcase(os.path.abspath(self.ind["foelge_mappe"])))
        mapper = {os.path.abspath(os.path.dirname(f)) for f in filer}
        slettet = 0
        for mappe in sorted(mapper, key=len, reverse=True):
            while True:
                nc = os.path.normcase(mappe)
                if nc in beskyt or not nc.startswith(rod + os.sep):
                    break
                try:
                    indhold = os.listdir(mappe)
                except OSError:
                    break
                if any(n.lower() not in self.SKRALD for n in indhold):
                    break
                try:
                    slet_tom_mappe(mappe)
                    slettet += 1
                except OSError as e:
                    log_fejl(f"Slet tom mappe {mappe}: {e}")
                    break
                mappe = os.path.dirname(mappe)
        return slettet

    @staticmethod
    def tomme_tekst(n):
        return f"  ·  {n} tom(me) mappe(r) slettet" if n else ""

    # ---------- mapper der springes over ----------
    def spring_mappe_over(self, mappe):
        mappe = os.path.normpath(mappe)
        liste = self.ind.setdefault("spring_over", [])
        if os.path.normcase(mappe) not in {os.path.normcase(m) for m in liste}:
            liste.append(mappe)
            self.gem()
        # fjern billeder fra den mappe (og undermapper) fra visningen med det samme
        n = os.path.normcase(mappe) + os.sep
        væk = [s_ for _, s_, _ in self.resultater if os.path.normcase(os.path.dirname(s_)) + os.sep == n
               or os.path.normcase(s_).startswith(n)]
        self.fjern_fra_visning(væk)
        self.status.config(text=f"Mappen '{os.path.basename(mappe)}' springes nu over i søgningen "
                                f"({len(væk)} billede(r) fjernet fra visningen). Ret det under Mapper.")

    def administrer_spring_over(self):
        vin = tk.Toplevel(self)
        vin.title("Mapper der springes over")
        vin.geometry("620x360")
        vin.transient(self)
        vin.grab_set()
        ttk.Label(vin, text="Billeder i disse mapper (og deres undermapper) kommer ikke med,\n"
                  "når du trykker I dag, I går eller Vis seneste.").pack(anchor="w", padx=12, pady=(12, 6))
        ramme = ttk.Frame(vin)
        ramme.pack(fill="both", expand=True, padx=12)
        lb = tk.Listbox(ramme, font=(SKRIFT, 10), activestyle="none")
        lb.pack(side="left", fill="both", expand=True)
        knapper = ttk.Frame(ramme)
        knapper.pack(side="left", fill="y", padx=(8, 0))
        liste = self.ind.setdefault("spring_over", [])

        def opdater():
            lb.delete(0, "end")
            for m in liste:
                lb.insert("end", m + ("" if os.path.isdir(m) else "   (findes ikke)"))
            self.gem()

        def tilfoej():
            m = filedialog.askdirectory(parent=vin, title="Vælg en mappe der skal springes over",
                                        initialdir=self.mappe.get())
            if m:
                m = os.path.normpath(m)
                if os.path.normcase(m) == os.path.normcase(os.path.normpath(self.mappe.get())):
                    messagebox.showinfo("Søgemappen", "Det er selve søgemappen – vælg en undermappe.", parent=vin)
                    return
                if os.path.normcase(m) not in {os.path.normcase(x) for x in liste}:
                    liste.append(m)
                opdater()

        def fjern():
            v = lb.curselection()
            if v:
                del liste[v[0]]
                opdater()

        ttk.Button(knapper, text="Tilføj mappe…", command=tilfoej, width=16).pack(pady=3)
        ttk.Button(knapper, text="Fjern", command=fjern, width=16).pack(pady=3)
        ttk.Button(vin, text="Luk", command=vin.destroy).pack(pady=12)
        opdater()

    def tidligere_navne(self, maal):
        """Navne man har brugt før (nyeste først) + navngivne undermapper der allerede findes i målet."""
        navne = list(self.ind.get("navne_historik", []))
        kendt = {n.lower() for n in navne}
        maaneder = {m.lower() for m in MAANEDER}

        def er_dato_mappe(n):
            rent = re.sub(r"\d{4}", "", n.lower()).strip(" -_")
            return bool(re.fullmatch(r"[\d\s\-_.]+", n)) or rent in maaneder

        fundne = []
        kunder = {k.lower() for k in self.ind.get("kunder", [])}

        def kig(mappe, dybde):
            try:
                under = [d for d in os.listdir(mappe) if os.path.isdir(os.path.join(mappe, d))]
            except OSError:
                return
            for d in under:
                if er_dato_mappe(d) or d.lower() in kunder:   # årstal/måned/kunde -> se indeni
                    if dybde < 4:
                        kig(os.path.join(mappe, d), dybde + 1)
                else:
                    fundne.append(d)
        kig(maal, 1)
        for n in sorted(set(fundne), key=str.lower):
            if n.lower() not in kendt:
                navne.append(n)
                kendt.add(n.lower())
        return navne

    def navneforslag(self, liste):
        navne = {self.mappenavn(s_) for s_ in liste}
        navne.discard("")
        if len(navne) == 1:
            return navne.pop()
        return self.ind.get("sidste_navn", "")

    def marker(self, sti, hover=False):
        if sti not in self.felter:
            return
        maerke, kort_bg = self.felter[sti][2], self.felter[sti][5]
        if sti in self.valgte:
            kort_bg.config(image=self.kort_billeder["valgt"])
            maerke.place(x=MINI - 14, y=MINI + 10, width=24, height=24)
            maerke.lift()
        else:
            kort_bg.config(image=self.kort_billeder["hover" if hover else ""])
            maerke.place_forget()

    def opdater_valgt_tal(self):
        n = len(self.valgte)
        self.valgt_tal.config(text=f"{n} valgt" if n else "",
                              style=("F_ffffff.Antal.TLabel" if "F_" in str(self.valgt_tal.cget("style"))
                                     else "Antal.TLabel") if n else "Panel.TLabel")

    def klik(self, sti, e):
        ctrl, shift = e.state & 0x0004, e.state & 0x0001
        stier = [s for _, s, _ in self.resultater]
        if shift and self.anker in stier and sti in stier:
            # Shift+klik: vælg alt fra det sidst klikkede billede til dette
            a, b = sorted((stier.index(self.anker), stier.index(sti)))
            if not ctrl:
                gamle = list(self.valgte)
                self.valgte.clear()
                for s in gamle:
                    self.marker(s)
            for s in stier[a:b + 1]:
                self.valgte.add(s)
                self.marker(s, hover=(s == sti))
            self.opdater_valgt_tal()
            return
        self.anker = sti
        if not ctrl:  # uden Ctrl: kun ét valgt
            gamle = list(self.valgte)
            self.valgte.clear()
            for s in gamle:
                self.marker(s)
        if sti in self.valgte:
            self.valgte.discard(sti)
        else:
            self.valgte.add(sti)
        self.marker(sti, hover=True)
        self.opdater_valgt_tal()

    def valgt_liste(self):
        return [s for _, s, _ in self.resultater if s in self.valgte]

    def aabn(self, sti):
        """Åbn billedet i standardprogrammet. Prøver flere måder, fordi den
        almindelige metode kan fejle for OneDrive-filer og Fotos-appen."""
        sti = os.path.normpath(sti)
        fejl = None
        for metode in (
            lambda: subprocess.Popen(["explorer.exe", sti]),
            lambda: os.startfile(sti),
            lambda: subprocess.Popen(["rundll32.exe", "shell32.dll,ShellExec_RunDLL", sti]),
        ):
            try:
                metode()
                return
            except Exception as e:
                fejl = e
        messagebox.showerror("Kunne ikke åbne billedet",
                             f"Billedet kunne ikke åbnes:\n{sti}\n\n{fejl}")

    def tegn_paa(self):
        v = self.valgt_liste()
        if not v:
            messagebox.showinfo("Vælg et billede", "Klik på et billede først.")
            return
        self.aaben_tegner(v[0])

    def aaben_tegner(self, sti):
        if er_video(sti):
            messagebox.showinfo("Video", "Man kan kun tegne og skrive på billeder, ikke på videoer.")
            return
        try:
            Tegner(self, sti)
        except Exception as e:
            messagebox.showerror("Fejl", f"Billedet kunne ikke åbnes til tegning:\n{e}")

    def efter_redigering(self, sti, over):
        if over and sti in self.felter:
            self.billeder.pop(sti, None)
            self.felter[sti][1].config(image="", text="Indlæser…")
            self.mini_koe.put((self.generation, sti))
        self.status.config(text=f"Billedet er gemt: {sti}")

    def aabn_billede(self):
        v = self.valgt_liste()
        if not v:
            messagebox.showinfo("Vælg et billede", "Klik på et billede først.")
        for sti in v[:10]:
            self.aabn(sti)

    def aabn_mappe(self, sti):
        """Åbner mappen med billedet markeret (Stifinder)."""
        sti = os.path.normpath(sti)
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", sti])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(sti)])
        except OSError as e:
            messagebox.showerror("Kunne ikke åbne mappen", str(e))

    def vis_i_mappe(self):
        v = self.valgt_liste()
        if not v:
            messagebox.showinfo("Vælg et billede", "Klik på et billede først.")
            return
        subprocess.Popen(["explorer", "/select,", os.path.normpath(v[0])])

    def vaelg_alle(self):
        for _, sti, _ in self.resultater:
            self.valgte.add(sti)
            self.marker(sti)
        self.opdater_valgt_tal()

    # ---------- flyt / kopiér ----------
    def byg_menu(self, menu, flyt):
        menu.delete(0, "end")
        mapper = self.maalmapper()
        for m in mapper:
            findes = os.path.isdir(m["sti"])
            menu.add_command(label=m["navn"] + ("" if findes else "  (findes ikke)"),
                             state="normal" if findes else "disabled",
                             command=lambda sti=m["sti"]: self.flyt_kopier(sti, flyt))
        if mapper:
            menu.add_separator()
        menu.add_command(label="Anden mappe…", command=lambda: self.flyt_kopier(None, flyt))
        menu.add_command(label="Mine mapper…", command=self.administrer_mapper)

    def flyt_kopier(self, maal, flyt):
        ord_ = "flytte" if flyt else "kopiere"
        liste = self.valgt_liste()
        if not liste:
            if not self.resultater:
                messagebox.showinfo("Ingen billeder", "Find nogle billeder først.")
                return
            if not messagebox.askyesno("Ingen valgt",
                                       f"Du har ikke valgt nogle billeder.\n\nVil du {ord_} alle "
                                       f"{len(self.resultater)} viste billeder?"):
                return
            liste = [s for _, s, _ in self.resultater]
        if maal is None:
            maal = filedialog.askdirectory(title=f"Vælg hvor billederne skal {ord_}s hen")
            if not maal:
                return
            maal = os.path.normpath(maal)
        # nyt navn med numre (1, 2, 3 …)? – første billede taget får nummer 1
        nyt_navn = ""
        navn_for = {}                     # sti -> navn (når billederne deles op efter sted)
        kunde, kunde_for = "", {}
        if self.spoerg_navn.get():
            med_gps = [(s_, self.gps_for(s_)) for s_ in liste if self.gps_for(s_)]
            nv = NavneVindue(self, len(liste), self.navneforslag(liste), self.tidligere_navne(maal),
                             steder=grupper_steder(med_gps) if med_gps else None,
                             kan_slaa_op=bool(self.ind.get("stednavne")))
            svar, kunde = nv.svar, nv.kunde.strip().rstrip(".")
            if svar is None:              # Annullér = gør ingenting
                return
            if isinstance(svar, tuple):   # "Del op efter sted"
                _, pr_fil, felt = svar
                felt = felt.strip().rstrip(".")
                navn_for = {s_: (pr_fil.get(s_) or felt) for s_ in liste}
                nyt_navn = ""
            else:
                nyt_navn = svar.strip().rstrip(".")
            alle_navne = {n for n in ([nyt_navn] + list(navn_for.values())) if n}
            if any(t in n for n in alle_navne | {kunde} for t in self.UGYLDIGE_TEGN):
                messagebox.showwarning("Ugyldigt navn", "Navnet må ikke indeholde disse tegn:\n\n"
                                       + "  ".join(self.UGYLDIGE_TEGN))
                return
            for n in sorted(alle_navne, key=lambda n: n != nyt_navn):
                hist = [h for h in self.ind.get("navne_historik", []) if h.lower() != n.lower()]
                self.ind["navne_historik"] = ([n] + hist)[:100]
            if nyt_navn:
                self.ind["sidste_navn"] = nyt_navn
            if kunde:
                kh = [k for k in self.ind.get("kunder", []) if k.lower() != kunde.lower()]
                self.ind["kunder"] = ([kunde] + kh)[:50]
            sk = self.ind.setdefault("sted_kunde", {})
            if navn_for and nv._kunde_auto:
                # delt op efter sted og kunden ikke rettet i hånden: hvert sted får sin egen huskede kunde
                kunde_for = {s_: sk.get((n or "").lower(), kunde) for s_, n in navn_for.items()}
            else:
                kunde_for = {s_: kunde for s_ in liste}
            for s_ in liste:              # husk hvilken kunde navnet/stedet hører til
                n = navn_for.get(s_, nyt_navn) if navn_for else nyt_navn
                if n:
                    sk[n.lower()] = kunde_for.get(s_, kunde)
            if alle_navne:
                tid = {s_: t_ for t_, s_, _ in self.resultater}
                liste = sorted(liste, key=lambda s_: tid.get(s_, 0))
        if not self.spoerg_navn.get():
            kunde, kunde_for = "", {}
        naeste = {}                       # mappe -> næste nummer
        ok, fejl, flyttet = 0, [], []
        maaneder = bool(self.brug_maaneder.get())
        if maaneder:
            omlaeg_maanedsmapper(maal, dybde=1)   # gamle '2026 oktober' i målet -> 2026\\oktober
        brugte = {}
        for sti in liste:
            fil_navn = navn_for.get(sti, nyt_navn) if navn_for else nyt_navn
            if fil_navn:
                brugte[fil_navn] = brugte.get(fil_navn, 0) + 1
            try:
                k_ = kunde_for.get(sti, kunde) if kunde_for else kunde
                if k_:
                    # med kunde: kunde › sted › årstal › måned  (fx Civica › Grævlingeløkken 46C › 2026 › november)
                    mappe = os.path.join(maal, k_, *([fil_navn] if fil_navn else []))
                    if maaneder:
                        mappe = os.path.join(mappe, maanedsmappe(sti))
                else:
                    # uden kunde som før: årstal › måned › navn
                    mappe = os.path.join(maal, maanedsmappe(sti)) if maaneder else maal
                    if fil_navn:   # nyt navn -> egen undermappe med det navn
                        mappe = os.path.join(mappe, fil_navn)
                os.makedirs(mappe, exist_ok=True)
            except OSError as e:
                fejl.append(f"{os.path.basename(sti)}: {e}")
                continue
            if os.path.normcase(os.path.dirname(sti)) == os.path.normcase(mappe):
                continue  # ligger allerede der
            if fil_navn:
                ext = os.path.splitext(sti)[1]
                try:
                    stammer = {os.path.splitext(f)[0].lower() for f in os.listdir(mappe)}
                except OSError:
                    stammer = set()
                n = naeste.get(mappe, 1)
                while f"{fil_navn} {n}".lower() in stammer:   # spring optagne numre over
                    n += 1
                naeste[mappe] = n + 1
                dest = os.path.join(mappe, f"{fil_navn} {n}{ext}")
            else:
                dest = os.path.join(mappe, os.path.basename(sti))
                base, ext = os.path.splitext(dest)
                i = 1
                while os.path.exists(dest):
                    dest = f"{base} ({i}){ext}"
                    i += 1
            try:
                if flyt:
                    shutil.move(sti, dest)
                    flyttet.append(sti)
                else:
                    shutil.copy2(sti, dest)
                ok += 1
            except OSError as e:
                fejl.append(f"{os.path.basename(sti)}: {e}")
        tomme = 0
        if flyttet:
            self.fjern_fra_visning(flyttet)
            tomme = self.ryd_tomme_mapper(flyttet)
        navn = os.path.basename(maal) or maal
        if navn_for and brugte:
            dele = ", ".join(f"'{n}' ({a})" for n, a in sorted(brugte.items(), key=lambda x: -x[1])[:4])
            hvor = f" delt op efter sted: {dele}" + (" …" if len(brugte) > 4 else "")
        else:
            hvor = f" i mappen '{nyt_navn}' som '{nyt_navn} 1, 2 …'" if nyt_navn else ""
        kunder_brugt = sorted({k for k in (list(kunde_for.values()) or [kunde]) if k})
        if kunder_brugt:
            hvor = " under " + ", ".join(f"'{k}'" for k in kunder_brugt) + hvor
        tekst = f"{ok} billede(r) {'flyttet' if flyt else 'kopieret'} til {navn}" + hvor + \
            (" (sorteret i årstal › måned)." if maaneder else ".")
        if nyt_navn or brugte or kunde or kunde_for:
            self.gem()
        tekst += self.tomme_tekst(tomme)
        self.status.config(text=tekst)
        if fejl:
            messagebox.showwarning("Nogle fejlede", tekst + "\n\nFejl:\n" + "\n".join(fejl[:10]))

    # ---------- følgesedler ----------
    def foelge_maal(self, spoerg=False, parent=None):
        """Mappen hvor følgesedler gemmes. Spørger hvis den ikke er valgt endnu."""
        m = self.ind.get("foelge_mappe", "")
        if spoerg or not m or not os.path.isdir(m):
            if not spoerg:
                messagebox.showinfo("Vælg mappe",
                                    "Vælg den mappe, hvor følgesedlerne skal ligge.\n\n"
                                    "Programmet laver selv undermapper: år \u2192 måned \u2192 sagsnummer.",
                                    parent=parent or self)
            valg = filedialog.askdirectory(parent=parent or self, title="Vælg mappen til følgesedler",
                                           initialdir=m or os.path.expanduser("~"))
            if not valg:
                return None
            self.ind["foelge_mappe"] = m = os.path.normpath(valg)
            self.gem()
            self.status.config(text=f"Følgesedler gemmes i: {m}")
        return m

    def sorter_foelgesedler(self, fra_filer=False):
        stier = [] if fra_filer else [s for s in self.valgt_liste() if not er_video(s)]
        if not stier:
            valgte = filedialog.askopenfilenames(
                parent=self, title="Vælg følgesedler (billeder eller PDF)",
                filetypes=[("Følgesedler", " ".join("*" + t for t in BILLEDTYPER + DOKUMENTTYPER)),
                           ("Alle filer", "*.*")])
            stier = [os.path.normpath(v) for v in valgte]
        if not stier or not self.foelge_maal():
            return
        try:
            migrer_sag_mapper(self.ind.get("foelge_mappe", ""))
        except Exception as e:
            log_fejl(f"Flyt gamle Sag-mapper: {e}")
        Foelgesedler(self, stier)

    def arkiv_mappe(self, spoerg=False, parent=None):
        """Mappen med arkivet (huskes). Første gang foreslås en fast mappe, der hedder noget med 'arkiv'."""
        m = self.ind.get("arkiv_mappe")
        if m and os.path.isdir(m) and not spoerg:
            return m
        forslag = m or next((x["sti"] for x in self.maalmapper() if "arkiv" in x["sti"].lower()), None) or \
            next((x["sti"] for x in self.maalmapper()), None)
        ny = filedialog.askdirectory(title="Vælg arkivmappen, der skal kunne søges i",
                                     initialdir=forslag or self.mappe.get(), parent=parent or self)
        if not ny:
            return None
        self.ind["arkiv_mappe"] = os.path.normpath(ny)
        self.gem()
        return self.ind["arkiv_mappe"]

    def soeg_arkiv(self):
        rod = self.arkiv_mappe()
        if rod:
            ArkivSoeg(self, rod)

    def soeg_foelgesedler(self, fane="alle"):
        rod = self.foelge_maal()
        if rod:
            FoelgeSoeg(self, rod, fane)

    def administrer_leverandoerer(self):
        vin = tk.Toplevel(self)
        vin.title("Leverandører")
        vin.geometry("520x380")
        vin.transient(self)
        vin.grab_set()
        ttk.Label(vin, text="Leverandører programmet genkender på følgesedlerne.\n"
                  "Nye kommer automatisk med, når du gemmer en seddel.").pack(anchor="w", padx=12, pady=(12, 6))
        ramme = ttk.Frame(vin)
        ramme.pack(fill="both", expand=True, padx=12)
        lb = tk.Listbox(ramme, font=(SKRIFT, 10), activestyle="none")
        lb.pack(side="left", fill="both", expand=True)
        knapper = ttk.Frame(ramme)
        knapper.pack(side="left", fill="y", padx=(8, 0))
        levs = self.ind.setdefault("leverandoerer", [])

        def opdater():
            levs.sort(key=lambda l: l["navn"].lower())
            lb.delete(0, "end")
            for l in levs:
                ekstra = ", ".join(([f"CVR {c}" for c in l.get("cvr", [])]) + l.get("noegler", []))
                lb.insert("end", l["navn"] + (f"   ({ekstra})" if ekstra else ""))
            self.gem()

        def valgt():
            s = lb.curselection()
            return levs[s[0]] if s else None

        def tilfoej():
            navn = simpledialog.askstring("Ny leverandør", "Navn:", parent=vin)
            if navn and navn.strip():
                levs.append({"navn": navn.strip(), "noegler": [], "cvr": []})
                opdater()

        def omdoeb():
            l = valgt()
            if l:
                ny = simpledialog.askstring("Omdøb", "Nyt navn:", initialvalue=l["navn"], parent=vin)
                if ny and ny.strip():
                    l["navn"] = ny.strip()
                    opdater()

        def fjern():
            l = valgt()
            if l and messagebox.askyesno("Fjern", f"Fjern {l['navn']}?", parent=vin):
                levs.remove(l)
                opdater()

        for tekst, fn in (("Tilføj…", tilfoej), ("Omdøb…", omdoeb), ("Fjern", fjern)):
            ttk.Button(knapper, text=tekst, command=fn, width=14).pack(pady=3)
        cif = ttk.Frame(vin)
        cif.pack(fill="x", padx=12, pady=(8, 0))
        ttk.Label(cif, text="Sagsnummeret har altid").pack(side="left")
        cifre = tk.IntVar(value=int(self.ind.get("sag_cifre", 5)))

        def gem_cifre():
            try:
                self.ind["sag_cifre"] = max(1, min(12, int(cifre.get())))
                self.gem()
            except (tk.TclError, ValueError):
                pass
        ttk.Spinbox(cif, from_=1, to=12, textvariable=cifre, width=4, command=gem_cifre).pack(side="left", padx=6)
        ttk.Label(cif, text="cifre").pack(side="left")
        vin.bind("<Destroy>", lambda e: gem_cifre() if e.widget is vin else None)
        ttk.Button(vin, text="Luk", command=vin.destroy).pack(pady=12)
        opdater()

    def slet_dubletter(self):
        dubletter = [s for s in self.skjulte_dubletter if os.path.exists(s)]
        if not dubletter:
            messagebox.showinfo("Ingen dubletter", "Der er ingen skjulte dubletter i den seneste søgning.\n\n"
                                "Tryk I dag, I går eller Vis seneste først.")
            return
        navne = "\n".join(os.path.basename(d) for d in dubletter[:12])
        if len(dubletter) > 12:
            navne += f"\n… og {len(dubletter) - 12} mere"
        if not messagebox.askyesno("Læg dubletter i papirkurven",
                                   f"{len(dubletter)} fil(er) er nøjagtige kopier af et andet billede:\n\n{navne}\n\n"
                                   "Originalerne bliver liggende. Skal kopierne i papirkurven?", icon="warning"):
            return
        ok, væk = 0, []
        for d in dubletter:
            try:
                if til_papirkurv(d):
                    ok += 1
                    væk.append(d)
            except Exception as e:
                log_fejl(f"Slet dublet {d}: {e}")
        self.skjulte_dubletter = []
        self.status.config(text=f"✓ {ok} dublet(ter) lagt i papirkurven." + self.tomme_tekst(self.ryd_tomme_mapper(væk)))

    # ---------- omdøb ----------
    UGYLDIGE_TEGN = '\\/:*?"<>|'

    def kopi_som_jpg(self):
        """Laver en JPG-kopi ved siden af hvert valgt billede (fx IMG_1234.HEIC -> IMG_1234.jpg).
        Originalen røres ikke. Dato, GPS og andre oplysninger følger med."""
        liste = [s_ for s_ in self.valgt_liste() if not er_video(s_)]
        if not liste:
            messagebox.showinfo("Vælg billeder", "Klik på det eller de billeder, du vil have en JPG-kopi af, først.")
            return
        self.config(cursor="watch")
        self.update()
        ok, fejl, nye = 0, [], []
        for sti in liste:
            base, ext = os.path.splitext(sti)
            dest = base + (" kopi.jpg" if ext.lower() in (".jpg", ".jpeg") else ".jpg")
            b2, e2 = os.path.splitext(dest)
            i = 1
            while os.path.exists(dest):
                dest = f"{b2} ({i}){e2}"
                i += 1
            try:
                with Image.open(sti) as img:
                    kw = {"quality": 92, "optimize": True}
                    try:
                        ex = img.getexif()
                        if len(ex):
                            ex[0x0112] = 1          # billedet drejes rigtigt, så nulstil retning
                            kw["exif"] = ex.tobytes()
                    except Exception:
                        pass
                    if img.info.get("icc_profile"):
                        kw["icc_profile"] = img.info["icc_profile"]
                    ud = ImageOps.exif_transpose(img).convert("RGB")
                ud.save(dest, "JPEG", **kw)
                st = os.stat(sti)
                os.utime(dest, (st.st_atime, st.st_mtime))   # behold datoen
                ok += 1
                nye.append(dest)
            except Exception as e:
                fejl.append(f"{os.path.basename(sti)}: {e}")
        self.config(cursor="")
        if len(nye) == 1:
            tekst = f"JPG-kopi lavet: {os.path.basename(nye[0])} (i mappen {vis_mappe_navn(nye[0])})."
        else:
            tekst = f"{ok} JPG-kopi(er) lavet ved siden af originalerne."
        self.status.config(text=tekst)
        if fejl:
            messagebox.showwarning("Nogle kunne ikke kopieres", "\n".join(fejl[:15]))

    def omdoeb_billeder(self):
        liste = self.valgt_liste()
        if not liste:
            messagebox.showinfo("Vælg billeder", "Klik på det billede, du vil omdøbe, først.")
            return
        if len(liste) == 1:
            gammel_navn = os.path.splitext(os.path.basename(liste[0]))[0]
            navn = simpledialog.askstring("Omdøb billede", "Nyt navn:", initialvalue=gammel_navn, parent=self)
        else:
            navn = simpledialog.askstring(
                "Omdøb billeder",
                f"Fælles navn til de {len(liste)} billeder.\n"
                f"De får numre bagefter, fx  \"Sommerferie 1\", \"Sommerferie 2\" …",
                parent=self)
        if navn is None:
            return
        navn = navn.strip().rstrip(".")
        if not navn:
            messagebox.showinfo("Intet navn", "Skriv et navn.")
            return
        if any(t in navn for t in self.UGYLDIGE_TEGN):
            messagebox.showwarning("Ugyldigt navn",
                                   "Navnet må ikke indeholde disse tegn:\n\n" + "  ".join(self.UGYLDIGE_TEGN))
            return

        cifre = len(str(len(liste)))
        omdoebt, fejl = {}, []
        nummer = 0
        for sti in liste:
            ext = os.path.splitext(sti)[1]
            mappe = os.path.dirname(sti)
            if len(liste) == 1:
                nyt = navn
            else:  # næste ledige nummer, så eksisterende billeder ikke rammes
                while True:
                    nummer += 1
                    nyt = f"{navn} {nummer:0{cifre}d}"
                    kandidat = os.path.join(mappe, nyt + ext)
                    if not os.path.exists(kandidat) or os.path.normcase(kandidat) == os.path.normcase(sti):
                        break
            ny_sti = os.path.join(mappe, nyt + ext)
            if os.path.normcase(ny_sti) == os.path.normcase(sti):
                if ny_sti != sti:  # kun store/små bogstaver ændret
                    try:
                        os.rename(sti, ny_sti)
                        omdoebt[sti] = ny_sti
                    except OSError as e:
                        fejl.append(f"{os.path.basename(sti)}: {e}")
                continue
            if os.path.exists(ny_sti):
                fejl.append(f"{os.path.basename(sti)}: \"{nyt + ext}\" findes allerede i mappen")
                continue
            try:
                os.rename(sti, ny_sti)
                omdoebt[sti] = ny_sti
            except OSError as e:
                fejl.append(f"{os.path.basename(sti)}: {e}")

        for gammel, ny in omdoebt.items():
            self.resultater = [(t, ny if s == gammel else s, b) for t, s, b in self.resultater]
            if gammel in self.felter:
                felt = self.felter.pop(gammel)
                felt[3].config(text=os.path.basename(ny))
                self.felter[ny] = felt
                for w in (felt[0], *felt[0].winfo_children()):
                    w.bind("<Button-1>", lambda e, s=ny: self.klik(s, e))
                    w.bind("<Double-1>", lambda e, s=ny: self.aabn(s))
                    w.bind("<Button-3>", lambda e, s=ny: self.hoejreklik(s, e))
                    w.bind("<Enter>", lambda e, s=ny: self.marker(s, hover=True))
                    w.bind("<Leave>", lambda e, s=ny: self.marker(s, hover=False))
            if gammel in self.billeder:
                self.billeder[ny] = self.billeder.pop(gammel)
            if self.anker == gammel:
                self.anker = ny
            if gammel in self.valgte:
                self.valgte.discard(gammel)
                self.valgte.add(ny)

        tekst = f"{len(omdoebt)} billede(r) omdøbt."
        self.status.config(text=tekst)
        if fejl:
            messagebox.showwarning("Nogle kunne ikke omdøbes",
                                   tekst + "\n\n" + "\n".join(fejl[:10]))

    def delete_tast(self, e):
        if isinstance(self.focus_get(), (ttk.Entry, ttk.Spinbox, ttk.Combobox, tk.Entry, tk.Spinbox)):
            return  # brugeren skriver i et felt
        self.slet_billeder()

    def slet_billeder(self):
        liste = self.valgt_liste()
        if not liste:
            messagebox.showinfo("Vælg billeder", "Klik på de billeder, du vil slette, først.")
            return
        if len(liste) == 1:
            spm = f"Vil du slette dette billede?\n\n{os.path.basename(liste[0])}"
        else:
            spm = f"Vil du slette de {len(liste)} valgte billeder?"
        spm += "\n\nDe lægges i papirkurven, så du kan hente dem igen."
        if not messagebox.askyesno("Slet billeder", spm, icon="warning", default="no"):
            return
        slettet, fejl = [], []
        self.config(cursor="watch")
        self.update()
        try:
            for sti in liste:
                try:
                    if til_papirkurv(sti):
                        slettet.append(sti)
                    else:
                        fejl.append(os.path.basename(sti))
                except Exception as e:
                    fejl.append(f"{os.path.basename(sti)}: {e}")
        finally:
            self.config(cursor="")
        if slettet:
            self.fjern_fra_visning(slettet)
        tekst = f"{len(slettet)} billede(r) lagt i papirkurven." + self.tomme_tekst(self.ryd_tomme_mapper(slettet))
        self.status.config(text=tekst)
        if fejl:
            messagebox.showwarning("Nogle kunne ikke slettes",
                                   tekst + "\n\nKunne ikke slettes:\n" + "\n".join(fejl[:10]))

    def fjern_fra_visning(self, stier):
        stier = set(stier)
        for sti in stier:
            if sti in self.felter:
                self.felter[sti][0].destroy()
                del self.felter[sti]
            self.billeder.pop(sti, None)
            self.valgte.discard(sti)
        if self.anker in stier:
            self.anker = None
        self.resultater = [r for r in self.resultater if r[1] not in stier]
        self.placer()
        self.opdater_valgt_tal()

    # ---------- mine mapper ----------
    def administrer_mapper(self):
        vin = tk.Toplevel(self)
        vin.title("Mine mapper")
        vin.geometry("560x340")
        vin.transient(self)
        vin.grab_set()
        ttk.Label(vin, text="Mapper der vises i menuerne Flyt til mappe og Kopiér til mappe:"
                  ).pack(anchor="w", padx=12, pady=(12, 4))
        ramme = ttk.Frame(vin)
        ramme.pack(fill="both", expand=True, padx=12)
        lb = tk.Listbox(ramme, font=("Segoe UI", 10), activestyle="none")
        lb.pack(side="left", fill="both", expand=True)
        knapper = ttk.Frame(ramme)
        knapper.pack(side="left", fill="y", padx=(8, 0))
        mapper = self.maalmapper()

        def opdater(vaelg=None):
            lb.delete(0, "end")
            for m in mapper:
                lb.insert("end", f"{m['navn']}   —   {m['sti']}")
            if vaelg is not None and mapper:
                lb.selection_set(vaelg)
            self.gem()

        def valgt():
            s = lb.curselection()
            return s[0] if s else None

        def tilfoej():
            sti = filedialog.askdirectory(parent=vin, title="Vælg en mappe")
            if not sti:
                return
            sti = os.path.normpath(sti)
            navn = simpledialog.askstring("Navn", "Hvad skal mappen hedde i menuen?",
                                          initialvalue=os.path.basename(sti) or sti, parent=vin)
            if navn:
                mapper.append({"navn": navn.strip(), "sti": sti})
                opdater(len(mapper) - 1)

        def omdoeb():
            i = valgt()
            if i is None:
                return
            navn = simpledialog.askstring("Omdøb", "Nyt navn:", initialvalue=mapper[i]["navn"], parent=vin)
            if navn:
                mapper[i]["navn"] = navn.strip()
                opdater(i)

        def fjern():
            i = valgt()
            if i is not None:
                del mapper[i]
                opdater(min(i, len(mapper) - 1) if mapper else None)

        def flyt(retning):
            i = valgt()
            if i is None:
                return
            j = i + retning
            if 0 <= j < len(mapper):
                mapper[i], mapper[j] = mapper[j], mapper[i]
                opdater(j)

        for tekst, fn in (("Tilføj mappe…", tilfoej), ("Omdøb…", omdoeb), ("Fjern", fjern),
                          ("Flyt op", lambda: flyt(-1)), ("Flyt ned", lambda: flyt(1))):
            ttk.Button(knapper, text=tekst, command=fn, width=16).pack(pady=3)
        ttk.Button(vin, text="Luk", command=vin.destroy).pack(pady=12)
        lb.bind("<Double-1>", lambda e: omdoeb())
        opdater(0 if mapper else None)


    # ---------- personer / ansigter ----------
    def opdater_personliste(self):
        navne = sorted(self.personer, key=str.lower)
        self.person_boks.config(values=["Alle"] + navne)
        if self.person.get() not in ["Alle"] + navne:
            self.person.set("Alle")

    def gem_personer(self):
        skriv_json(PERSON_FIL, self.personer)
        self.ikke_personer = {n: v for n, v in self.ikke_personer.items() if n in self.personer}
        skriv_json(IKKE_FIL, self.ikke_personer)
        self.ikke_filer = {n: v for n, v in self.ikke_filer.items() if n in self.personer}
        skriv_json(IKKE_FILER_FIL, self.ikke_filer)
        self.opdater_personliste()

    def hent_motor(self):
        if self.motor:
            return self.motor
        if not ANSIGT_MULIGT:
            messagebox.showerror("Ansigtsgenkendelse mangler",
                                 "Pakken til ansigtsgenkendelse (opencv) er ikke installeret.\n"
                                 "Kør Installer.bat igen for at installere den.")
            return None
        if not (os.path.exists(MODEL_FIND) and os.path.exists(MODEL_GENKEND)):
            messagebox.showerror("Ansigtsgenkendelse mangler",
                                 "Filerne til ansigtsgenkendelse mangler i mappen 'modeller'.\n"
                                 "Kør Installer.bat igen.")
            return None
        try:
            self.config(cursor="watch")
            self.update()
            self.motor = Ansigter()
        except Exception as e:
            messagebox.showerror("Fejl", f"Ansigtsgenkendelsen kunne ikke starte:\n{e}")
        finally:
            self.config(cursor="")
        return self.motor

    def hoejreklik(self, sti, e):
        if sti not in self.valgte:
            self.klik(sti, type("E", (), {"state": 0})())
        n = len(self.valgte)
        flere = f" {n} billeder" if n > 1 else ""
        F = FARVE
        menu = tk.Menu(self, tearoff=0, bg="white", fg=F["tekst"], activebackground="#fdf0cc",
                       activeforeground=F["tekst"], font=(SKRIFT, 10), bd=1, relief="solid")

        video = er_video(sti)
        kun_billede = "disabled" if video else "normal"
        p = self.aktiv_person
        if p and not video and p in self.personer:
            menu.add_command(label=f"✓  Ja, det er {p}{' på alle' if n > 1 else ''}",
                             foreground="#047857", activeforeground="#047857", activebackground="#d1fae5",
                             command=lambda: self.person_svar(True))
            menu.add_command(label=f"✗  Det er ikke {p}{' på nogen af dem' if n > 1 else ''}",
                             foreground="#b45309", activeforeground="#b45309", activebackground="#fef3c7",
                             command=lambda: self.person_svar(False))
            menu.add_separator()
        menu.add_command(label="▶  Afspil video" if video else "Åbn", accelerator="Dobbeltklik",
                         command=lambda: self.aabn(sti))
        menu.add_command(label="Vis i mappe",
                         command=lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(sti)]))
        gps = self.gps_for(sti)
        menu.add_command(label="Vis stedet på kort" if gps else "Vis stedet på kort (ingen GPS i billedet)",
                         state="normal" if gps else "disabled", command=lambda: aabn_kort(gps))
        menu.add_command(label=f"Spring mappen '{os.path.basename(os.path.dirname(sti))}' over i søgningen",
                         command=lambda: self.spring_mappe_over(os.path.dirname(sti)))
        menu.add_separator()
        menu.add_command(label="✏  Tegn og skriv på billedet…", state=kun_billede,
                         command=lambda: self.aaben_tegner(sti))
        menu.add_command(label=f"Omdøb{flere}…", accelerator="F2", command=self.omdoeb_billeder)
        menu.add_command(label=f"Lav kopi som JPG{flere.replace(' ', ' af ', 1) if flere else ''}",
                         state=kun_billede, command=self.kopi_som_jpg)
        menu.add_command(label=f"Sortér{flere} som følgeseddel…", state=kun_billede,
                         command=self.sorter_foelgesedler)
        menu.add_separator()

        flyt_under = tk.Menu(menu, tearoff=0, bg="white", fg=F["tekst"], activebackground="#fef3c7",
                             activeforeground=F["tekst"], font=(SKRIFT, 10))
        self.byg_menu(flyt_under, flyt=True)
        menu.add_cascade(label=f"Flyt{flere} til mappe", menu=flyt_under)
        kopi_under = tk.Menu(menu, tearoff=0, bg="white", fg=F["tekst"], activebackground="#d1fae5",
                             activeforeground=F["tekst"], font=(SKRIFT, 10))
        self.byg_menu(kopi_under, flyt=False)
        menu.add_cascade(label=f"Kopiér{flere} til mappe", menu=kopi_under)
        menu.add_separator()

        menu.add_command(label="Hvem er på billedet?…", state=kun_billede,
                         command=lambda: self.laer_person(sti))
        menu.add_command(label="Vælg alle", accelerator="Ctrl+A", command=self.vaelg_alle)
        menu.add_separator()
        menu.add_command(label=f"Slet{flere}…", accelerator="Delete", foreground="#dc2626",
                         activeforeground="#dc2626", activebackground="#fee2e2", command=self.slet_billeder)
        self.hoejreklik_menu = menu  # gem reference så undermenuerne ikke forsvinder
        try:
            menu.tk_popup(e.x_root, e.y_root)
        finally:
            menu.grab_release()

    def person_svar(self, ja):
        """Brugeren siger ja/nej til at den søgte person er på de valgte billeder."""
        p = self.aktiv_person
        if not p or p not in self.personer or not self.hent_motor():
            return
        liste = [s for s in self.valgt_liste() if not er_video(s)]
        fjern, antal = [], 0
        self.config(cursor="watch")
        self.update()
        try:
            for sti in liste:
                vektorer = self.motor.ansigter_i(sti)
                if not vektorer:
                    continue
                pos = np.asarray(self.personer[p], dtype=np.float32)
                A = np.asarray(vektorer, dtype=np.float32)
                v = A[int((A @ pos.T).max(axis=1).argmax())]   # ansigtet der ligner mest
                rund = [round(float(x), 4) for x in v]
                if ja:
                    if float((pos @ v).max()) < 0.97:            # spring næsten-ens eksempler over
                        self.personer[p].append(rund)
                        antal += 1
                else:
                    self.ikke_personer.setdefault(p, []).append(rund)
                    noegle = os.path.normcase(sti)
                    if noegle not in self.ikke_filer.setdefault(p, []):
                        self.ikke_filer[p].append(noegle)
                    fjern.append(sti)
                    antal += 1
        finally:
            self.config(cursor="")
        self.motor.gem()
        self.gem_personer()
        if fjern:
            self.fjern_fra_visning(fjern)
        if ja:
            self.status.config(text=f"Tak! {p} kendes nu fra {len(self.personer[p])} ansigter "
                                    f"({antal} nye). Næste søgning bliver bedre.")
        else:
            self.status.config(text=f"{antal} billede(r) fjernet – programmet husker, at det ikke er {p}.")

    def laer_fra_fil(self):
        sti = filedialog.askopenfilename(title="Vælg et billede af personen",
                                         filetypes=[("Billeder", " ".join("*" + t for t in BILLEDTYPER)),
                                                    ("Alle filer", "*.*")])
        if sti:
            self.laer_person(os.path.normpath(sti))

    def laer_person(self, sti, forael=None):
        """Viser ansigterne i et billede, så man kan sige hvem de er."""
        if er_video(sti):
            messagebox.showinfo("Video", "Vælg et billede af personen – videoer kan ikke bruges her.")
            return
        if not self.hent_motor():
            return
        try:
            self.config(cursor="watch")
            self.update()
            ansigter = self.motor.ansigter_med_udsnit(sti)
        except Exception as e:
            messagebox.showerror("Fejl", f"Billedet kunne ikke læses:\n{e}")
            return
        finally:
            self.config(cursor="")
        if not ansigter:
            messagebox.showinfo("Ingen ansigter",
                                "Jeg kunne ikke finde nogle ansigter i det billede.\n"
                                "Prøv et billede, hvor personen ses tydeligt forfra.")
            return

        vin = tk.Toplevel(forael or self)
        vin.title("Hvem er på billedet?")
        vin.transient(forael or self)
        vin.grab_set()
        ttk.Label(vin, text="Klik på et ansigt og skriv, hvem det er. Gentag for de andre, "
                  "hvis du vil.", wraplength=520).pack(anchor="w", padx=12, pady=(12, 6))

        ramme = tk.Frame(vin)
        ramme.pack(padx=12, pady=6)
        fotos, rammer = [], []
        valgt = {"i": None}

        def vaelg(i):
            valgt["i"] = i
            for j, f in enumerate(rammer):
                f.config(highlightbackground=FARVE["valgt"] if j == i else FARVE["kant"])
            # foreslå et navn hvis ansigtet ligner en kendt person
            bedst, score = "", 0.0
            for navn, eks in self.personer.items():
                sc = Ansigter.ligner([ansigter[i][1]], eks)
                if sc > score:
                    bedst, score = navn, sc
            if score >= LIGHED:
                navn_var.set(bedst)
                hint.config(text=f"Ligner {bedst}")
            else:
                hint.config(text="")
            felt.focus_set()

        for i, (udsnit, _) in enumerate(ansigter[:24]):
            foto = ImageTk.PhotoImage(udsnit)
            fotos.append(foto)
            f = tk.Frame(ramme, highlightthickness=3, highlightbackground="#dddddd")
            f.grid(row=i // 6, column=i % 6, padx=4, pady=4)
            lbl = tk.Label(f, image=foto, cursor="hand2")
            lbl.pack()
            lbl.bind("<Button-1>", lambda e, i=i: vaelg(i))
            rammer.append(f)
        vin.fotos = fotos

        nederst = ttk.Frame(vin)
        nederst.pack(fill="x", padx=12, pady=12)
        ttk.Label(nederst, text="Navn:").pack(side="left")
        navn_var = tk.StringVar()
        felt = ttk.Combobox(nederst, textvariable=navn_var, width=20,
                            values=sorted(self.personer, key=str.lower))
        felt.pack(side="left", padx=6)
        hint = ttk.Label(nederst, text="", foreground=FARVE["valgt"])
        hint.pack(side="left", padx=6)

        def gem_ansigt():
            i = valgt["i"]
            navn = navn_var.get().strip()
            if i is None:
                messagebox.showinfo("Vælg et ansigt", "Klik først på et ansigt.", parent=vin)
                return
            if not navn or navn == "Alle":
                messagebox.showinfo("Skriv et navn", "Skriv hvem personen er.", parent=vin)
                return
            # brug samme stavemåde som en eksisterende person
            for kendt in self.personer:
                if kendt.lower() == navn.lower():
                    navn = kendt
            vektor = [round(float(x), 4) for x in ansigter[i][1]]
            self.personer.setdefault(navn, []).append(vektor)
            self.gem_personer()
            rammer[i].config(highlightbackground="#34a853")
            felt.config(values=sorted(self.personer, key=str.lower))
            antal = len(self.personer[navn])
            hint.config(text=f"Gemt! {navn} kendes nu fra {antal} ansigt(er).")
            navn_var.set("")
            valgt["i"] = None

        ttk.Button(nederst, text="Gem", command=gem_ansigt).pack(side="left", padx=6)
        ttk.Button(nederst, text="Luk", command=vin.destroy).pack(side="right")
        felt.bind("<Return>", lambda e: gem_ansigt())
        if len(ansigter) == 1:
            vaelg(0)
        return vin

    def administrer_personer(self):
        vin = tk.Toplevel(self)
        vin.title("Personer")
        vin.geometry("480x360")
        vin.transient(self)
        vin.grab_set()
        ttk.Label(vin, text="Personer programmet kan genkende. Jo flere billeder en person er lært\n"
                  "fra, jo bedre bliver genkendelsen (3–5 forskellige billeder er godt).",
                  ).pack(anchor="w", padx=12, pady=(12, 6))
        ramme = ttk.Frame(vin)
        ramme.pack(fill="both", expand=True, padx=12)
        lb = tk.Listbox(ramme, font=("Segoe UI", 10), activestyle="none")
        lb.pack(side="left", fill="both", expand=True)
        knapper = ttk.Frame(ramme)
        knapper.pack(side="left", fill="y", padx=(8, 0))

        def navne():
            return sorted(self.personer, key=str.lower)

        def opdater():
            lb.delete(0, "end")
            for n in navne():
                nej = len(self.ikke_personer.get(n, []))
                lb.insert("end", f"{n}   ({len(self.personer[n])} ansigt(er)"
                                 + (f", {nej} nej-svar)" if nej else ")"))

        def valgt():
            s = lb.curselection()
            return navne()[s[0]] if s else None

        def tilfoej():
            sti = filedialog.askopenfilename(parent=vin, title="Vælg et billede af personen",
                                             filetypes=[("Billeder", " ".join("*" + t for t in BILLEDTYPER)),
                                                        ("Alle filer", "*.*")])
            if sti:
                ny_vin = self.laer_person(os.path.normpath(sti), forael=vin)
                if ny_vin:
                    vin.wait_window(ny_vin)
                    vin.grab_set()
                opdater()

        def omdoeb():
            n = valgt()
            if not n:
                return
            ny = simpledialog.askstring("Omdøb", "Nyt navn:", initialvalue=n, parent=vin)
            if ny and ny.strip() and ny.strip() != n:
                ny = ny.strip()
                self.personer.setdefault(ny, []).extend(self.personer.pop(n))
                if n in self.ikke_personer:
                    self.ikke_personer.setdefault(ny, []).extend(self.ikke_personer.pop(n))
                if n in self.ikke_filer:
                    self.ikke_filer.setdefault(ny, []).extend(self.ikke_filer.pop(n))
                if self.person.get() == n:
                    self.person.set(ny)
                self.gem_personer()
                opdater()

        def glem():
            n = valgt()
            if n and messagebox.askyesno("Glem person", f"Skal programmet glemme {n}?", parent=vin):
                del self.personer[n]
                self.gem_personer()
                opdater()

        def nulstil_nej():
            n = valgt()
            if not n:
                return
            antal = len(self.ikke_personer.get(n, []))
            if not antal:
                messagebox.showinfo("Ingen nej-svar", f"Du har ikke sagt 'Det er ikke {n}' til nogen billeder.",
                                    parent=vin)
                return
            if messagebox.askyesno("Nulstil nej-svar",
                                   f"Glem de {antal} gange du har sagt 'Det er ikke {n}'?\n\n"
                                   "Brug det hvis programmet er begyndt at overse billeder af personen.",
                                   parent=vin):
                self.ikke_personer.pop(n, None)
                self.ikke_filer.pop(n, None)
                self.gem_personer()
                opdater()

        def glem_seneste():
            n = valgt()
            if n and self.personer[n]:
                self.personer[n].pop()
                if not self.personer[n]:
                    del self.personer[n]
                self.gem_personer()
                opdater()

        for tekst, fn in (("Lær fra billede…", tilfoej), ("Omdøb…", omdoeb),
                          ("Fortryd seneste ansigt", glem_seneste), ("Nulstil nej-svar", nulstil_nej),
                          ("Glem person", glem)):
            ttk.Button(knapper, text=tekst, command=fn, width=22).pack(pady=3)
        ttk.Button(vin, text="Luk", command=vin.destroy).pack(pady=12)
        opdater()


def log_fejl(tekst):
    try:
        os.makedirs(KONFIG_MAPPE, exist_ok=True)
        with open(FEJL_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.datetime.now():%d-%m-%Y %H:%M:%S} ---\n{tekst}\n")
    except Exception:
        pass


def _vis_uventet_fejl(self, typ, vaerdi, tb):
    """Uventede fejl vises i en besked og skrives i fejl.log (en .exe har intet konsolvindue)."""
    import traceback
    tekst = "".join(traceback.format_exception(typ, vaerdi, tb))
    log_fejl(tekst)
    try:
        messagebox.showerror("Der skete en fejl",
                             f"{vaerdi}\n\nDetaljer er gemt i:\n{FEJL_LOG}", parent=self)
    except Exception:
        pass


App.report_callback_exception = _vis_uventet_fejl


def selvtest(ud_fil):
    """Tjekker at alle dele virker (bruges når .exe-filen er bygget). Skriver resultatet som JSON."""
    r = {}

    def tjek(navn, fn):
        try:
            v = fn()
            r[navn] = "ok" if v in (None, True) else str(v)
        except Exception as e:
            r[navn] = f"FEJL: {e}"

    tjek("billeder (Pillow)", lambda: (Image.new("RGB", (10, 10)), None)[1])
    tjek("iPhone-billeder (HEIC)", lambda: (__import__("pillow_heif"), None)[1])
    tjek("ansigtsgenkendelse", lambda: (Ansigter(), None)[1])
    tjek("video", lambda: (cv2.VideoCapture, None)[1])
    tjek("PDF", lambda: (__import__("pypdfium2").PdfDocument.new(), None)[1])
    tjek("tekstlæsning (Windows OCR)",
         lambda: True if _ocr_windows(Image.new("RGB", (400, 120), "white")) is not None
         else "ikke tilgængelig – felterne skal skrives i hånden")
    tjek("vindue (Tk)", lambda: (lambda t: (t.destroy(), None)[1])(tk.Tk()))
    with open(ud_fil, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    vigtige = ["billeder (Pillow)", "vindue (Tk)", "PDF"]
    return 0 if all(r[k] == "ok" for k in vigtige) else 1


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--selvtest":
        sys.exit(selvtest(sys.argv[2]))
    try:
        App().mainloop()
    except Exception:
        import traceback
        log_fejl(traceback.format_exc())
        raise
