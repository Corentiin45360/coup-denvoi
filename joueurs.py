"""Données joueurs (xG, xA, minutes, penalties) pour l'onglet Lineup -> joueurs.json
Source : pages publiques d'Understat (5 grands championnats seulement). Une seule requête
par championnat et par jour, pas d'API. Merci de créditer Understat quand tu publies."""
import difflib, json, re, time, unicodedata, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

CODES = {"Premier League": "EPL", "La Liga": "La_liga", "Bundesliga": "Bundesliga",
         "Serie A": "Serie_A", "Ligue 1": "Ligue_1"}
BASE = "https://understat.com/league/"
# noms football-data.co.uk -> noms Understat (ceux qui diffèrent trop pour être devinés)
ALIAS = {"man city": "manchester city", "man united": "manchester united", "newcastle": "newcastle united",
         "nott m forest": "nottingham forest", "wolves": "wolverhampton wanderers", "ath madrid": "atletico madrid",
         "ath bilbao": "athletic club", "sociedad": "real sociedad", "betis": "real betis",
         "vallecano": "rayo vallecano", "celta": "celta vigo", "la coruna": "deportivo la coruna",
         "santander": "racing santander", "ein frankfurt": "eintracht frankfurt", "m gladbach": "borussia m gladbach",
         "dortmund": "borussia dortmund", "leverkusen": "bayer leverkusen", "fc koln": "fc cologne",
         "stuttgart": "vfb stuttgart", "leipzig": "rasenballsport leipzig", "milan": "ac milan",
         "paris sg": "paris saint germain", "hamburg": "hamburger sv", "mainz": "mainz 05",
         "union berlin": "union berlin", "bremen": "werder bremen", "augsburg": "augsburg"}

def telecharger(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (projet perso coup-denvoi)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

ENTETES_JSON = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json, text/javascript, */*; q=0.01"}

def telecharger_json(chemin, referer):
    """Understat charge maintenant ses données par de petites requêtes JSON (/getLeagueData/...)."""
    req = urllib.request.Request("https://understat.com/" + chemin, headers={
        "User-Agent": "Mozilla/5.0 (projet perso coup-denvoi)", "Referer": "https://understat.com/" + referer, **ENTETES_JSON})
    with urllib.request.urlopen(req, timeout=30) as r:
        brut = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip
            brut = gzip.decompress(brut)
    return json.loads(brut.decode("utf-8"))

def donnees_ligue(code, annee):
    """(teams, players, dates) : d'abord l'adresse JSON actuelle, sinon l'ancienne page HTML.
    En cas d'échec, l'erreur explique ce qui a été reçu."""
    infos = []
    try:
        d = telecharger_json(f"getLeagueData/{code}/{annee}", f"league/{code}/{annee}")
        if isinstance(d, dict):
            teams = d.get("teams") or d.get("teamsData")
            players = d.get("players") or d.get("playersData")
            dates = d.get("dates") or d.get("datesData") or []
            if teams and players:
                return teams, players, dates
            infos.append(f"getLeagueData : réponse reçue, clés {sorted(d)[:8]}")
        else:
            infos.append(f"getLeagueData : réponse de type {type(d).__name__}")
    except urllib.error.HTTPError as err:
        infos.append(f"getLeagueData : HTTP {err.code}")
    except Exception as err:
        infos.append(f"getLeagueData : {err}")
    try:
        html = telecharger(f"{BASE}{code}/{annee}")
        teams, players, dates = extraire(html, "teamsData"), extraire(html, "playersData"), extraire(html, "datesData") or []
        if teams and players:
            return teams, players, dates
        infos.append(f"page HTML : {len(html)} caractères, sans données")
    except Exception as err:
        infos.append(f"page HTML : {err}")
    raise RuntimeError(" ; ".join(infos))

def tirs_du_match(id_match):
    """Liste des tirs d'un match : {"h": [...], "a": [...]}."""
    try:
        d = telecharger_json(f"getMatchData/{id_match}", f"match/{id_match}")
        t = d.get("shots") if isinstance(d, dict) else None
        if t and ("h" in t or "a" in t):
            return t
    except Exception as err:
        print("getMatchData indisponible", id_match, err)
    return extraire(telecharger(f"https://understat.com/match/{id_match}"), "shotsData") or {}

def reparer(txt):
    if "Ã" in txt or "Ä" in txt:
        try:
            return txt.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return txt

def extraire(html, nom):
    """Understat range ses données dans la page : var nom = JSON.parse('\\x7B...')."""
    m = re.search(r"var\s+" + nom + r"\s*=\s*JSON\.parse\('(.*?)'\)", html, re.S)
    if not m:
        return None
    brut = m.group(1).encode("utf-8").decode("unicode_escape")
    try:
        return json.loads(brut)
    except ValueError:
        return json.loads(brut.encode("latin-1").decode("utf-8"))

def norm(s):
    s = unicodedata.normalize("NFD", reparer(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()

def trouver(nom_fd, titres):
    cible = ALIAS.get(norm(nom_fd), norm(nom_fd))
    par_norm = {norm(t): t for t in titres}
    if cible in par_norm:
        return par_norm[cible]
    for n, t in par_norm.items():
        if cible in n or n in cible:
            return t
    proche = difflib.get_close_matches(cible, list(par_norm), 1, 0.6)
    return par_norm[proche[0]] if proche else None

def poste(p):
    t = (p or "").split()
    return {"GK": "G", "D": "D", "M": "M", "F": "F"}.get(t[0], "?") if t else "?"

def equipe(titre, teams, players):
    hist = teams.get("history", [])
    n = len(hist)
    mine = [p for p in players if titre in p.get("team_title", "").split(",")]
    joueurs = []
    for p in sorted(mine, key=lambda p: -int(p["time"]))[:14]:
        g, xg = int(p["goals"]), float(p["xG"])
        npg, npxg = int(p.get("npg", g)), float(p.get("npxG", xg))
        pm = g - npg                          # penalties marqués (exact)
        pt = max(pm, round((xg - npxg) / 0.76))  # penalties tirés (estimation : un penalty vaut 0,76 xG)
        joueurs.append({"n": reparer(p["player_name"]), "p": poste(p.get("position")), "j": int(p["games"]),
                        "min": int(p["time"]), "b": g, "xg": round(xg, 2), "xa": round(float(p["xA"]), 2), "a": int(p.get("assists", 0)), "a": int(p.get("assists", 0)),
                        "tirs": int(p["shots"]), "pc": int(p["key_passes"]), "pm": pm, "pt": pt})
    return {"u": titre, "n": n,
            "xg": round(sum(float(h["xG"]) for h in hist) / n, 2) if n else None,
            "xga": round(sum(float(h["xGA"]) for h in hist) / n, 2) if n else None,
            "joueurs": joueurs}

def derniers5(titre, annee, dates, nb=5):
    """Joueurs décisifs sur les nb derniers matchs de championnat de l'équipe."""
    mes = [d for d in dates if d.get("isResult") and titre in (d["h"]["title"], d["a"]["title"])]
    joues = sorted(mes, key=lambda d: d["datetime"])[-nb:]
    stat, vus = {}, 0
    for d in joues:
        time.sleep(2)
        tirs = tirs_du_match(d["id"]).get("h" if d["h"]["title"] == titre else "a", [])
        vus += 1
        dans = set()
        for t in tirs:
            p = stat.setdefault(reparer(t["player"]), {"b": 0, "a": 0, "pc": 0, "tirs": 0, "tc": 0, "xg": 0.0, "xa": 0.0, "m": set()})
            p["tirs"] += 1
            xg = float(t.get("xG") or 0)
            p["xg"] += xg
            p["tc"] += t.get("result") in ("Goal", "SavedShot")
            if t.get("result") == "Goal":
                p["b"] += 1
                p["m"].add(d["id"])
            ass = t.get("player_assisted")
            if ass:
                q = stat.setdefault(reparer(ass), {"b": 0, "a": 0, "pc": 0, "tirs": 0, "tc": 0, "xg": 0.0, "xa": 0.0, "m": set()})
                q["pc"] += 1
                q["xa"] += xg
                if t.get("result") == "Goal":
                    q["a"] += 1
                    q["m"].add(d["id"])
    liste = [{"n": n, "b": p["b"], "a": p["a"], "pc": p["pc"], "tirs": p["tirs"], "tc": p["tc"], "xg": round(p["xg"], 2), "xa": round(p["xa"], 2), "dec": len(p["m"])}
             for n, p in stat.items()]
    liste.sort(key=lambda p: (-p["dec"], -(p["b"] + p["a"]), -p["pc"]))
    par_dec = liste[:8]
    return {"n": vus, "j": par_dec, "tous": [{"n": p["n"], "xg": p["xg"], "xa": p["xa"], "b": p["b"], "a": p["a"]} for p in liste if p["xg"] or p["xa"]]}

def construire(data, pages, annee=None):
    """pages : {championnat: (teamsData, playersData)} -> {nom football-data: fiche}"""
    voulus = {}
    for e in data["matchs"]:
        if e["lg"] in pages:
            voulus.setdefault(e["lg"], set()).update((e["h"], e["a"]))
    sortie = {}
    for lg, noms in voulus.items():
        teams, players, dates = pages[lg]
        liste = list(teams.values()) if isinstance(teams, dict) else teams
        par_titre = {t["title"]: t for t in liste}
        for fd in noms:
            titre = trouver(fd, par_titre)
            if titre:
                sortie[fd] = equipe(titre, par_titre[titre], players)
                if annee and dates:
                    try:
                        sortie[fd]["d5"] = derniers5(titre, annee, dates)
                    except Exception as err:
                        print("derniers matchs indisponibles", fd, err)
                        sortie[fd]["d5"] = None
            else:
                print("équipe non trouvée :", lg, fd)
    return sortie

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    annee = now.year if now.month >= 7 else now.year - 1
    data = json.load(open("data.json", encoding="utf-8"))
    pages, erreurs = {}, []
    for lg in sorted({e["lg"] for e in data["matchs"] if e["lg"] in CODES}):
        try:
            teams, players, dates = donnees_ligue(CODES[lg], annee)
            if teams and players:
                pages[lg] = (teams, players, dates)
            else:
                erreurs.append(f"{lg} : données Understat introuvables (équipes {bool(teams)}, joueurs {bool(players)})")
        except Exception as err:
            erreurs.append(f"{lg} : {err}")
        time.sleep(3)
    sortie = construire(data, pages, annee) if pages else {}
    for e in erreurs:
        print("ERREUR", e)
    # le fichier est toujours écrit : le site affiche alors la raison de l'échec
    with open("joueurs.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "source": "Understat", "erreurs": erreurs,
                   "equipes": sortie}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(sortie), "équipes écrites,", len(erreurs), "erreur(s)")
