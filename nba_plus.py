"""NBA : cotes du soir (écart, total, moneyline) et blessés -> nba_plus.json
Source : API publique non documentée d'ESPN (site.api.espn.com), sans clé. Lignes DraftKings quand ESPN les affiche.
Écrit aussi un diagnostic pour vérifier ce que l'API renvoie vraiment."""
import json, re, time, urllib.error, urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BASES = ["https://site.api.espn.com/apis/site/v2/sports/basketball/nba/",
         "https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/"]  # la 2e répond quand la 1re refuse (403)
SURNOMS = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE",
           "Mavericks": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GSW", "Rockets": "HOU", "Pacers": "IND",
           "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA", "Bucks": "MIL", "Timberwolves": "MIN",
           "Pelicans": "NOP", "Knicks": "NYK", "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Suns": "PHX",
           "Trail Blazers": "POR", "Kings": "SAC", "Spurs": "SAS", "Raptors": "TOR", "Jazz": "UTA", "Wizards": "WAS"}
ALIAS = {"NY": "NYK", "GS": "GSW", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA"}


HOTE = [None]  # adresse ESPN qui a répondu : on la garde pour les appels suivants


def lire(chemin):
    """Lit chemin sur ESPN en essayant les deux adresses ; garde celle qui répond."""
    derniere = None
    for base in ([HOTE[0]] if HOTE[0] else BASES):
        req = urllib.request.Request(base + chemin, headers={"User-Agent": "statsco-robot", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                data = json.loads(r.read().decode("utf-8"))
            HOTE[0] = base
            return data
        except Exception as err:
            derniere = err
    raise derniere


def abr(equipe):
    """Abréviation Statsco d'une équipe ESPN (objet team ou nom complet)."""
    if isinstance(equipe, dict):
        nom = equipe.get("displayName") or equipe.get("name") or ""
        for s, a in SURNOMS.items():
            if nom.endswith(s):
                return a
        a = str(equipe.get("abbreviation") or "").upper()
        return ALIAS.get(a, a) or None
    nom = str(equipe or "")
    for s, a in SURNOMS.items():
        if nom.endswith(s):
            return a
    return None


def nombre(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def cotes_jour(data):
    """{(domicile, extérieur): ligne} pour un jour de scoreboard ESPN."""
    out = {}
    for ev in data.get("events", []):
        try:
            comp = ev["competitions"][0]
            eq = {c.get("homeAway"): c for c in comp.get("competitors", [])}
            h, a = abr(eq["home"]["team"]), abr(eq["away"]["team"])
            odds = (comp.get("odds") or [None])[0]
            if not (h and a and odds):
                continue
            det = str(odds.get("details") or "")
            fav, ligne = None, None
            m = re.match(r"\s*([A-Za-z]+)\s*([+-]?\d+(?:\.\d+)?)", det)
            if m:
                f = ALIAS.get(m.group(1).upper(), m.group(1).upper())
                fav, ligne = f, abs(float(m.group(2)))
            elif det.strip().upper() in ("EVEN", "PK", "PICK"):
                ligne = 0.0
            ho, ao = odds.get("homeTeamOdds") or {}, odds.get("awayTeamOdds") or {}
            if fav is None and ligne is None:
                sp = nombre(odds.get("spread"))
                if sp is not None:
                    fav, ligne = (h if sp < 0 else a), abs(sp)
            out[(h, a)] = {"fav": fav, "ligne": ligne, "total": nombre(odds.get("overUnder")),
                           "mh": nombre(ho.get("moneyLine")), "ma": nombre(ao.get("moneyLine")),
                           "src": (odds.get("provider") or {}).get("name") or ""}
        except (KeyError, IndexError, TypeError):
            continue
    return out


def blesses(data):
    out = {}
    for eq in data.get("injuries", []):
        ab = abr({"displayName": eq.get("displayName")})
        if not ab:
            continue
        liste = []
        for i in eq.get("injuries", []):
            ath = i.get("athlete") or {}
            nom = ath.get("displayName") or ath.get("fullName")
            if not nom:
                continue
            det = i.get("details") or {}
            liste.append({"n": nom, "s": i.get("status") or "", "c": str(i.get("shortComment") or det.get("type") or "")[:140]})
        out[ab] = liste
    return out


if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    et = datetime.now(ZoneInfo("America/New_York")).date()
    erreurs, diag, cotes, bl = [], [], {}, {}
    champs = ""
    for k in range(-1, 7):
        jour = et + timedelta(days=k)
        try:
            data = lire("scoreboard?dates=" + jour.strftime("%Y%m%d"))
            if not champs and data.get("events"):
                champs = ", ".join(sorted((data["events"][0].get("competitions") or [{}])[0].keys()))
            for (h, a), v in cotes_jour(data).items():
                cotes[f"{jour.isoformat()}|{h}|{a}"] = v
            time.sleep(0.5)
        except Exception as err:
            erreurs.append(f"scoreboard {jour} : {err}")
    diag.append(f"{len(cotes)} matchs avec cotes" + (" · ESPN : " + HOTE[0].split("/apis")[0] if HOTE[0] else ""))
    try:
        d = lire("injuries")
        bl = blesses(d)
        diag.append(f"blessés : {sum(len(v) for v in bl.values())} joueurs dans {len(bl)} équipes")
    except Exception as err:
        erreurs.append(f"injuries : {err}")
    diag.append("champs competition : " + champs)
    for e in erreurs:
        print("ERREUR", e)
    for x in diag:
        print(x)
    with open("nba_plus.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "source": "ESPN", "erreurs": erreurs, "diag": diag,
                   "cotes": cotes, "blesses": bl}, f, ensure_ascii=False, separators=(",", ":"))
