"""Faits de match + statistiques d'arbitres -> faits.json
Source : fichiers CSV publics de football-data.co.uk (aucune API, aucun site protégé).
Tout est calculé ici à partir des résultats : séries sans but encaissé, plus/moins de 2,5 buts,
confrontations directes, et par arbitre : matchs dirigés, cartons jaunes/rouges, fautes."""
import csv, io, json, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

BASE = "https://www.football-data.co.uk/"
LIGUES = {"E0": "Premier League", "SP1": "La Liga", "I1": "Serie A", "D1": "Bundesliga",
          "F1": "Ligue 1", "T1": "Süper Lig", "P1": "Primeira Liga"}
NB_SAISONS = 3  # saison en cours + 2 précédentes (confrontations directes, arbitres)

def telecharger(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (projet perso coup-denvoi)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        brut = r.read()
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        return brut.decode("latin-1")

def jour(s):
    for f in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime((s or "").strip(), f).date()
        except ValueError:
            pass

def num(r, k):
    try:
        return float(r[k])
    except (KeyError, ValueError, TypeError):
        return None

def codes_saisons(auj):
    debut = auj.year if auj.month >= 7 else auj.year - 1
    return [f"{(debut - i) % 100:02d}{(debut - i + 1) % 100:02d}" for i in range(NB_SAISONS)]

def lire_ligue(div, codes):
    """Matchs joués, du plus ancien au plus récent, avec l'indice de saison (0 = en cours)."""
    out = []
    for i, code in enumerate(codes):
        try:
            texte = telecharger(f"{BASE}mmz4281/{code}/{div}.csv")
        except Exception as err:
            print("indisponible", div, code, err)
            continue
        for r in csv.DictReader(io.StringIO(texte)):
            d, fh, fa = jour(r.get("Date")), num(r, "FTHG"), num(r, "FTAG")
            if r.get("HomeTeam") and d and fh is not None and fa is not None:
                out.append((d, i, r, int(fh), int(fa)))
    return sorted(out, key=lambda x: x[0])

def faits_equipe(matchs, eq):
    """Séries calculées sur la saison en cours (championnat)."""
    mm = [(r, fh, fa) if r["HomeTeam"] == eq else (r, fa, fh) for d, s, r, fh, fa in matchs
          if s == 0 and eq in (r["HomeTeam"], r["AwayTeam"])]
    mm = [(f, c) for r, f, c in mm]
    if not mm:
        return None
    def sur(n, fn):
        d = mm[-n:]
        return [sum(1 for m in d if fn(m)), len(d)]
    serie = lambda fn: next((i for i, m in enumerate(reversed(mm)) if not fn(m)), len(mm))
    return {"cs": sur(14, lambda m: m[1] == 0), "bs": sur(14, lambda m: m[0] == 0),
            "o25": sur(10, lambda m: m[0] + m[1] > 2), "u25": sur(10, lambda m: m[0] + m[1] < 3),
            "btts": sur(10, lambda m: m[0] > 0 and m[1] > 0),
            "inv": serie(lambda m: m[0] >= m[1]), "vic": serie(lambda m: m[0] > m[1]),
            "n": len(mm)}

def confrontations(matchs, a, b, n=7):
    mm = [(fh, fa, r["HomeTeam"]) for d, s, r, fh, fa in matchs
          if {r["HomeTeam"], r["AwayTeam"]} == {a, b}][-n:]
    if not mm:
        return None
    va = sum(1 for fh, fa, h in mm if (fh > fa) == (h == a) and fh != fa)
    nu = sum(1 for fh, fa, h in mm if fh == fa)
    return {"n": len(mm), "o25": sum(1 for x in mm if x[0] + x[1] > 2), "u25": sum(1 for x in mm if x[0] + x[1] < 3),
            "btts": sum(1 for x in mm if x[0] > 0 and x[1] > 0), "va": va, "nu": nu, "vb": len(mm) - va - nu}

def arbitres(matchs):
    """Par arbitre, dans CE championnat (3 dernières saisons) : matchs, jaunes, rouges, fautes par match."""
    t = {}
    for d, s, r, fh, fa in matchs:
        nom = (r.get("Referee") or "").strip()
        if not nom:
            continue
        a = t.setdefault(nom, {"m": 0, "hy": 0.0, "hr": 0.0, "f": 0.0, "mf": 0, "m0": 0})
        a["m"] += 1
        a["m0"] += 1 if s == 0 else 0
        j = [num(r, "HY"), num(r, "AY")]
        if None not in j:
            a["hy"] += sum(j)
        else:
            a["m"] -= 0  # jaunes manquantes : le match compte comme dirigé mais pas dans la moyenne
        a["hr"] += sum(x for x in (num(r, "HR"), num(r, "AR")) if x is not None)
        fl = [num(r, "HF"), num(r, "AF")]
        if None not in fl:
            a["f"] += sum(fl)
            a["mf"] += 1
    out = []
    for nom, a in t.items():
        if a["m"] >= 3:
            out.append({"n": nom, "m": a["m"], "m0": a["m0"], "hy": round(a["hy"] / a["m"], 2),
                        "hr": round(a["hr"] / a["m"], 2),
                        "f": round(a["f"] / a["mf"], 1) if a["mf"] else None})
    return sorted(out, key=lambda x: -x["m"])

def coef_xg(matchs):
    """Calibre un modèle simple : buts ≈ a × tirs cadrés + b × autres tirs (moindres carrés, 3 saisons du championnat)."""
    s11 = s12 = s22 = s1y = s2y = 0.0
    for d, s, r, fh, fa in matchs:
        for pref, g in (("H", fh), ("A", fa)):
            tirs, cad = num(r, pref + "S"), num(r, pref + "ST")
            if tirs is None or cad is None or cad > tirs:
                continue
            x1, x2 = cad, tirs - cad
            s11 += x1 * x1; s12 += x1 * x2; s22 += x2 * x2; s1y += x1 * g; s2y += x2 * g
    det = s11 * s22 - s12 * s12
    if det <= 0:
        return None
    a, b = (s1y * s22 - s2y * s12) / det, (s2y * s11 - s1y * s12) / det
    return (min(max(a, 0.15), 0.6), min(max(b, 0.0), 0.1))

def xg_equipe(matchs, eq, coef):
    """xG ESTIMÉ (pas le xG d'un fournisseur) : saison en cours, moyenne du championnat et 5 derniers matchs."""
    if not coef:
        return None
    a, b = coef
    lignes = []
    for d, s, r, fh, fa in matchs:
        if s != 0 or eq not in (r["HomeTeam"], r["AwayTeam"]):
            continue
        p, o = ("H", "A") if r["HomeTeam"] == eq else ("A", "H")
        v = []
        for k in (p, o):
            tirs, cad = num(r, k + "S"), num(r, k + "ST")
            if tirs is None or cad is None or cad > tirs:
                v = None
                break
            v.append(a * cad + b * (tirs - cad))
        if v:
            lignes.append(v)
    if not lignes:
        return None
    moy = lambda L, i: round(sum(x[i] for x in L) / len(L), 2)
    L5 = lignes[-5:]
    return {"xg": moy(lignes, 0), "xga": moy(lignes, 1), "n": len(lignes),
            "xg5": moy(L5, 0), "xga5": moy(L5, 1), "n5": len(L5)}

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    data = json.load(open("data.json", encoding="utf-8"))
    codes = codes_saisons(now.date())
    equipes, h2h, arb, erreurs, diag_xg = {}, {}, {}, [], {}
    for div, lg in LIGUES.items():
        duels = [(e["h"], e["a"]) for e in data["matchs"] if e["lg"] == lg]
        try:
            m = lire_ligue(div, codes)
        except Exception as err:
            erreurs.append(f"{lg} : {err}")
            continue
        if not m:
            erreurs.append(f"{lg} : aucun résultat lu")
            continue
        coef = coef_xg(m)
        avec = sum(1 for d_, s_, r_, a_, b_ in m if s_ == 0 and num(r_, "HS") is not None and num(r_, "HST") is not None)
        diag_xg[lg] = (f"{avec}/{sum(1 for x in m if x[1] == 0)} matchs de la saison avec tirs ; coefficients "
                       + (f"{coef[0]:.3f} / {coef[1]:.3f}" if coef else "non calculables"))
        for h, a in duels:
            for t in (h, a):
                if t not in equipes:
                    f = faits_equipe(m, t)
                    if f:
                        f["xg"] = xg_equipe(m, t, coef)
                        equipes[t] = f
            c = confrontations(m, h, a)
            if c:
                h2h[f"{h}|{a}"] = c
        arb[lg] = arbitres(m)
    for e in erreurs:
        print("ERREUR", e)
    with open("faits.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "source": "football-data.co.uk", "erreurs": erreurs,
                   "equipes": equipes, "h2h": h2h, "arbitres": arb, "diag_xg": diag_xg}, f, ensure_ascii=False, separators=(",", ":"))
    for k, v in diag_xg.items():
        print("xG estimé", k, ":", v)
    print(len(equipes), "équipes,", len(h2h), "confrontations,", sum(len(v) for v in arb.values()), "arbitres")
