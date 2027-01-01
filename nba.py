"""NBA -> nba.json
Source : API Ninjas (plan gratuit, clé dans la variable NINJAS_KEY), saison en cours : matchs, scores par quart-temps, classement.
Le robot garde tous les matchs en mémoire dans nba.json : après le premier lancement, il ne redemande que quelques jours."""
import json, os, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

API = "https://api.api-ninjas.com/v1/"
SURNOMS = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE",
           "Mavericks": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GSW", "Rockets": "HOU", "Pacers": "IND",
           "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA", "Bucks": "MIL", "Timberwolves": "MIN",
           "Pelicans": "NOP", "Knicks": "NYK", "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Suns": "PHX",
           "Trail Blazers": "POR", "Kings": "SAC", "Spurs": "SAS", "Raptors": "TOR", "Jazz": "UTA", "Wizards": "WAS"}
ALIAS = {"NY": "NYK", "GS": "GSW", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA"}


def appel(cle, chemin, params):
    url = API + chemin + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"X-Api-Key": cle, "Accept": "application/json", "User-Agent": "statsco-robot"})
    with urllib.request.urlopen(req, timeout=40) as r:
        x = json.loads(r.read().decode("utf-8"))
    return x if isinstance(x, list) else (x.get("data") or x.get("results") or []) if isinstance(x, dict) else []


def abr(t):
    """Abréviation officielle d'une équipe à partir de l'objet équipe de l'API."""
    if not isinstance(t, dict):
        return None
    nom = t.get("name") or ""
    for s, a in SURNOMS.items():
        if nom.endswith(s) or s in nom:
            return a
    a = (t.get("abbreviation") or "").upper()
    return ALIAS.get(a, a) or None


def quarts(ps):
    """period_scores {home:[..], away:[..]} -> [[dom],[ext]] (entiers) ou None."""
    try:
        h, a = ps["home"], ps["away"]
        return [[int(x) for x in h], [int(x) for x in a]]
    except (TypeError, KeyError, ValueError):
        return None


def compact(g):
    h, a = abr(g.get("home_team")), abr(g.get("away_team"))
    if not (h and a and g.get("game_id") is not None):
        return None
    st = str(g.get("status") or "").lower()
    s = "final" if st == "final" else "scheduled" if st in ("scheduled", "delayed") else st
    m = {"i": str(g["game_id"]), "d": g.get("date"), "t": g.get("start_time"), "s": s, "h": h, "a": a,
         "ty": str(g.get("season_type") or "regular").lower()}
    if s == "final":
        m["hs"], m["as"] = g.get("home_score"), g.get("away_score")
        q = quarts(g.get("period_scores"))
        if q:
            m["q"] = q
        if m["hs"] is None or m["as"] is None:
            return None
    return m


if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    et = datetime.now(ZoneInfo("America/New_York")).date()
    saison = now.year if now.month >= 8 else now.year - 1
    cle = os.environ.get("NINJAS_KEY", "").strip()
    try:
        anc = json.load(open("nba.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    memoire = {m["i"]: m for m in anc.get("matchs", [])} if anc.get("saison") == saison else {}
    erreurs, diag, champs, requetes = [], [], [], 0
    if not cle:
        erreurs.append("NINJAS_KEY absente : secret GitHub non configuré ou non transmis")
    else:
        def lire(params):
            global requetes
            requetes += 1
            time.sleep(0.4)
            return appel(cle, "basketballgames", dict(params, league="nba"))
        try:
            if sum(1 for m in memoire.values() if m["s"] == "final") < 20:
                # premier lancement : toute la saison déjà jouée, 50 matchs par page
                off = 0
                while off < 2500:
                    page = lire({"season": saison, "status": "final", "limit": 50, "offset": off})
                    for g in page:
                        if not champs and isinstance(g, dict):
                            champs = sorted(g.keys())
                        m = compact(g)
                        if m:
                            memoire[m["i"]] = m
                    if len(page) < 50:
                        break
                    off += 50
            # chaque lancement : 4 jours passés (scores), aujourd'hui et 5 jours à venir (programme)
            for k in range(-4, 6):
                jour = (et + timedelta(days=k)).isoformat()
                for g in lire({"date": jour, "limit": 50}):
                    if not champs and isinstance(g, dict):
                        champs = sorted(g.keys())
                    m = compact(g)
                    if m:
                        memoire[m["i"]] = m
        except urllib.error.HTTPError as err:
            erreurs.append(f"API Ninjas : HTTP {err.code}")
        except Exception as err:
            erreurs.append(f"API Ninjas : {err}")
    matchs = sorted(memoire.values(), key=lambda m: (m.get("t") or "", m["i"]))
    fin = [m for m in matchs if m["s"] == "final"]
    diag.append(f"{requetes} requêtes, {len(matchs)} matchs en mémoire dont {len(fin)} terminés")
    diag.append(f"{sum(1 for m in fin if m.get('q'))} matchs avec scores par quart-temps")
    diag.append("champs reçus : " + ", ".join(champs))
    for e in erreurs:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("nba.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": saison, "source": "API Ninjas",
                   "erreurs": erreurs, "diag": diag, "matchs": matchs}, f, ensure_ascii=False, separators=(",", ":"))
