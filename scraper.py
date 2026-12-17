"""Télécharge calendrier, résultats, tirs et cotes (football-data.co.uk)
et écrit data.json pour index.html. Aucune API, juste des fichiers CSV publics."""
import csv, io, json, math, urllib.request
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

BASE = "https://www.football-data.co.uk/"
LIGUES = {"E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga",
          "F1": "Ligue 1", "T1": "Süper Lig", "P1": "Primeira Liga"}
JOURS_AVANT = 3  # nombre de jours à l'avance

def telecharger(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (projet perso coup-denvoi)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        brut = r.read()
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        return brut.decode("latin-1")

def lire(texte):
    return [r for r in csv.DictReader(io.StringIO(texte)) if r.get("HomeTeam")]

def jour(s):
    for f in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s.strip(), f).date()
        except (ValueError, AttributeError):
            pass

def nombre(r, k):
    try:
        return float(r[k])
    except (KeyError, ValueError, TypeError):
        return None

def parties(lignes):
    """Matchs joués, du plus ancien au plus récent."""
    out = []
    for r in lignes:
        d, fh, fa = jour(r.get("Date", "")), nombre(r, "FTHG"), nombre(r, "FTAG")
        if d and fh is not None and fa is not None:
            out.append((d, r, fh, fa))
    return sorted(out, key=lambda x: x[0])

def matchs_equipe(played, equipe):
    res = []
    for d, r, fh, fa in played:
        if equipe not in (r["HomeTeam"], r["AwayTeam"]):
            continue
        dom = r["HomeTeam"] == equipe
        f, c = (fh, fa) if dom else (fa, fh)
        tirs = nombre(r, "HS" if dom else "AS")
        cad = nombre(r, "HST" if dom else "AST")
        res.append(dict(dom=dom, f=int(f), c=int(c), tirs=tirs, cad=cad,
                        adv=r["AwayTeam"] if dom else r["HomeTeam"],
                        r="V" if f > c else "D" if f < c else "N"))
    return res

def moy(liste, cle):
    v = [g[cle] for g in liste if g[cle] is not None]
    return round(sum(v) / len(v), 2) if v else None

def pct(liste, fn):
    return round(100 * sum(1 for g in liste if fn(g)) / len(liste)) if liste else None

def stats(tous, dom):
    lieu = [g for g in tous if g["dom"] == dom] or tous
    propre = [g for g in tous if g["dom"] == dom]
    return {
        "forme": "".join(g["r"] for g in tous[-5:]),
        "derniers": [[g["r"], g["f"], g["c"], g["dom"], g["adv"]] for g in tous[-5:]],
        "victoires": [sum(1 for g in propre if g["r"] == "V"), len(propre)],
        "bm": moy(lieu, "f"), "be": moy(lieu, "c"),
        "tirs": moy(lieu, "tirs"), "cadres": moy(lieu, "cad"),
        "btts": pct(tous, lambda g: g["f"] and g["c"]),
        "o25": pct(tous, lambda g: g["f"] + g["c"] > 2),
        "cs": pct(tous, lambda g: g["c"] == 0),
        "n": len(tous),
    }

def poisson(l, k):
    return math.exp(-l) * l ** k / math.factorial(k)

def modele(sh, sa):
    if sh["bm"] is None or sa["bm"] is None:
        return None
    lh, la = (sh["bm"] + sa["be"]) / 2, (sa["bm"] + sh["be"]) / 2
    w = d = o = t = 0
    for i in range(12):
        for j in range(12):
            p = poisson(lh, i) * poisson(la, j)
            t += p
            w += p * (i > j)
            d += p * (i == j)
            o += p * (i + j > 2)
    return {"lh": round(lh, 2), "la": round(la, 2),
            "btts": round(100 * (1 - math.exp(-lh)) * (1 - math.exp(-la))),
            "w": round(100 * w / t), "n": round(100 * d / t),
            "l": round(100 * (1 - (w + d) / t)), "o25": round(100 * o / t)}

def cotes(r):
    def v(*cles):
        for k in cles:
            x = nombre(r, k)
            if x:
                return x
    return {"h": v("AvgH", "B365H"), "n": v("AvgD", "B365D"), "a": v("AvgA", "B365A"),
            "o25": v("Avg>2.5", "B365>2.5")}

def paris(d, heure):
    if not heure:
        return ""
    dt = datetime.combine(d, datetime.strptime(heure.strip(), "%H:%M").time(), ZoneInfo("Europe/London"))
    return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%H:%M")

def construire(texte_calendrier, saisons, aujourdhui):
    fin = aujourdhui + timedelta(days=JOURS_AVANT)
    sortie = []
    for r in lire(texte_calendrier):
        ligue = LIGUES.get(r.get("Div"))
        d = jour(r.get("Date", ""))
        if not ligue or not d or not (aujourdhui <= d <= fin):
            continue
        played = saisons.get(r["Div"], [])
        h, a = r["HomeTeam"], r["AwayTeam"]
        th, ta = matchs_equipe(played, h), matchs_equipe(played, a)
        e = {"date": d.isoformat(), "t": paris(d, r.get("Time")), "lg": ligue, "h": h, "a": a,
             "cotes": cotes(r)}
        if th and ta:
            sh, sa = stats(th, True), stats(ta, False)
            e["s"] = {"h": sh, "a": sa, "p": modele(sh, sa)}
        sortie.append(e)
    return sorted(sortie, key=lambda e: (e["date"], e["t"]))

def saison_code(d):
    debut = d.year if d.month >= 7 else d.year - 1
    return f"{debut % 100:02d}{(debut + 1) % 100:02d}"

if __name__ == "__main__":
    aujourdhui = datetime.now(ZoneInfo("Europe/Paris")).date()
    code = saison_code(aujourdhui)
    saisons = {}
    for div in LIGUES:
        try:
            saisons[div] = parties(lire(telecharger(f"{BASE}mmz4281/{code}/{div}.csv")))
        except Exception as err:
            print("Résultats indisponibles", div, err)
    matchs = construire(telecharger(BASE + "fixtures.csv"), saisons, aujourdhui)
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({"maj": datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="minutes"),
                   "matchs": matchs}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(matchs), "matchs écrits")
