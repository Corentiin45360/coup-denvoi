"""Télécharge calendrier, résultats, tirs et cotes (football-data.co.uk)
et écrit data.json pour index.html. Aucune API, juste des fichiers CSV publics."""
import csv, io, json, math, re, urllib.request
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
        "jeux": [[g["r"], g["f"], g["c"], int(g["dom"])] for g in tous],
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

# Matchs ajoutés à la main quand fixtures.csv ne les contient pas (heures de Paris).
# Format : (date, heure, division, domicile, extérieur), noms comme dans football-data.co.uk.
MANUELS = [
    ("2027-01-01", "21:00", "E0", "Leeds", "Everton"),
    ("2027-01-02", "13:30", "E0", "Brighton", "Man United"),
    ("2027-01-02", "16:00", "E0", "Arsenal", "Ipswich"),
    ("2027-01-02", "16:00", "E0", "Brentford", "Crystal Palace"),
    ("2027-01-02", "16:00", "E0", "Liverpool", "Coventry"),
    ("2027-01-02", "16:00", "E0", "Nott'm Forest", "Fulham"),
    ("2027-01-02", "16:00", "E0", "Sunderland", "Hull"),
    ("2027-01-02", "18:30", "E0", "Bournemouth", "Aston Villa"),
    ("2027-01-03", "15:00", "E0", "Chelsea", "Newcastle"),
    ("2027-01-03", "17:30", "E0", "Man City", "Tottenham"),
]

def match_manuel(d, heure, div, h, a, saisons):
    played = saisons.get(div, [])
    th, ta = matchs_equipe(played, h), matchs_equipe(played, a)
    e = {"date": d.isoformat(), "t": heure, "lg": LIGUES[div], "h": h, "a": a, "cotes": {}}
    if th and ta:
        sh, sa = stats(th, True), stats(ta, False)
        e["s"] = {"h": sh, "a": sa, "p": modele(sh, sa)}
    else:
        print("Pas de statistiques pour", h, a, "(nom d'équipe différent dans football-data ?)")
    return e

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
    deja = {(e["date"], e["h"], e["a"]) for e in sortie}
    for ds, heure, div, h, a in MANUELS:
        d = jour(datetime.strptime(ds, "%Y-%m-%d").strftime("%d/%m/%Y"))
        if aujourdhui <= d <= fin and (ds, h, a) not in deja:
            sortie.append(match_manuel(d, heure, div, h, a, saisons))
    return sorted(sortie, key=lambda e: (e["date"], e["t"]))

# ---------- Saudi Pro League (saudimatches.com, pages HTML) ----------
import re, time
from html.parser import HTMLParser

SAUDI = "https://saudimatches.com/saudi-pro-league/"
DATE_RE = re.compile(r"^[A-Za-z]+, \d{1,2} [A-Za-z]+ \d{4}$")
MATCH_RE = re.compile(
    r"^(?P<h>.+?)(?P<sc>\d+\s*[–-]\s*\d+|\d{1,2}:\d{2})"
    r"(?:Finished|Scheduled|Postponed|Cancelled|Suspended|Live|FT|AET|Pen)?"
    r"(?P<a>.+?)\s*Round\s*(?P<r>\d+)\s*$")

class PageSaudi(HTMLParser):
    """Extrait, pour chaque lien de match, ses textes et ses logos, et les dates de la page."""
    def __init__(self):
        super().__init__()
        self.items, self.jour, self.cur, self.skip = [], None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip = True
        elif tag == "a" and "/matches/" in a.get("href", ""):
            self.cur = {"jour": self.jour, "t": [], "img": []}
        elif tag == "img" and self.cur is not None and "/football/teams/" in a.get("src", ""):
            self.cur["img"].append(a["src"])

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False
        elif tag == "a" and self.cur is not None:
            self.items.append(self.cur)
            self.cur = None

    def handle_data(self, data):
        txt = " ".join(data.split())
        if self.skip or not txt:
            return
        if self.cur is not None:
            self.cur["t"].append(txt)
        elif DATE_RE.match(txt):
            try:
                self.jour = datetime.strptime(txt, "%A, %d %B %Y").date()
            except ValueError:
                self.jour = None

def lire_page_saudi(html):
    p = PageSaudi()
    p.feed(html)
    out = []
    for it in p.items:
        m = MATCH_RE.match("".join(it["t"]).strip())
        if not m or not it["jour"]:
            continue
        sc = m["sc"]
        e = {"d": it["jour"], "h": m["h"].strip(), "a": m["a"].strip(), "round": int(m["r"]),
             "lh": it["img"][0] if len(it["img"]) > 0 else None,
             "la": it["img"][1] if len(it["img"]) > 1 else None}
        if ":" in sc:
            e["heure"] = sc
        else:
            x, y = re.split(r"\s*[–-]\s*", sc)
            e["fh"], e["fa"] = int(x), int(y)
        out.append(e)
    return out

def pages_saudi(chemin, fin=None, max_pages=10):
    """Télécharge les pages successives (50 matchs chacune) jusqu'à la dernière ou jusqu'à la date `fin`."""
    tout = []
    for n in range(1, max_pages + 1):
        html = telecharger(f"{SAUDI}{chemin}/" + (f"?page={n}" if n > 1 else ""))
        lignes = lire_page_saudi(html)
        tout += lignes
        suite = f"page={n + 1}" in html
        if not lignes or not suite or (fin and lignes[-1]["d"] > fin):
            break
        time.sleep(1)
    return tout

RES = {}  # résultats lus par source (pour retrouver les stats malgré les différences d'orthographe)

def saudi(aujourdhui):
    fin = aujourdhui + timedelta(days=JOURS_AVANT)
    res = pages_saudi("results")
    played = sorted(((r["d"], {"HomeTeam": r["h"], "AwayTeam": r["a"]}, r["fh"], r["fa"]) for r in res if "fh" in r),
                    key=lambda x: x[0])
    RES["saudi"] = played
    sortie = []
    for f in pages_saudi("fixtures", fin):
        if "heure" not in f or not (aujourdhui <= f["d"] <= fin):
            continue
        h, a = f["h"], f["a"]
        dt = datetime.combine(f["d"], datetime.strptime(f["heure"], "%H:%M").time(), ZoneInfo("Asia/Riyadh"))
        paris_dt = dt.astimezone(ZoneInfo("Europe/Paris"))
        e = {"date": paris_dt.date().isoformat(), "t": paris_dt.strftime("%H:%M"), "lg": "Saudi Pro League",
             "h": h, "a": a, "cotes": {}, "lh": f["lh"], "la": f["la"]}
        th, ta = matchs_equipe(played, h), matchs_equipe(played, a)
        if th and ta:
            sh, sa = stats(th, True), stats(ta, False)
            e["s"] = {"h": sh, "a": sa, "p": modele(sh, sa)}
        sortie.append(e)
    return sortie

def saison_code(d):
    debut = d.year if d.month >= 7 else d.year - 1
    return f"{debut % 100:02d}{(debut + 1) % 100:02d}"


# ---------------------------------------------------------------------------
# Cornerflick (données ouvertes, licence CC BY 4.0, "Data by Cornerflick - cornerflick.com")
# Sert aux championnats absents de football-data.co.uk. Pour en ajouter un autre
# (ex. la Ligue des champions en janvier), ajouter une ligne ici : slug -> nom affiché.
CORNERFLICK = {"saudi-pro-league": "Saudi Pro League"}
CF_BASE = "https://cornerflick.com/football/leagues/"
# fuseau supposé des heures affichées par Cornerflick (à vérifier au premier lancement)
CF_FUSEAU = "UTC"

def slugifier(nom):
    return re.sub(r"[^a-z0-9]+", "-", nom.lower()).strip("-")

def cle(row, inclut, exclut=("id", "url", "slug", "logo", "link")):
    for k in row:
        kl = k.lower()
        if any(i in kl for i in inclut) and not any(e in kl for e in exclut):
            return k

def resultats_cornerflick(texte):
    """CSV de la saison -> lignes au format football-data (HomeTeam, AwayTeam, FTHG, FTAG, Date)."""
    lignes = list(csv.DictReader(io.StringIO(texte)))
    if lignes:
        print("Cornerflick, colonnes :", list(lignes[0].keys()))
    sortie = []
    for r in lignes:
        kd = cle(r, ("date",))
        kh = cle(r, ("home",), ("id", "url", "slug", "logo", "link", "score", "goal"))
        ka = cle(r, ("away",), ("id", "url", "slug", "logo", "link", "score", "goal"))
        if not (kd and kh and ka):
            continue
        fh = fa = None
        for k in r:
            kl = k.lower()
            if "home" in kl and ("score" in kl or "goal" in kl) and r[k] not in ("", None):
                fh = r[k]
            if "away" in kl and ("score" in kl or "goal" in kl) and r[k] not in ("", None):
                fa = r[k]
        if fh is None or fa is None:
            ks = cle(r, ("score", "result"))
            m = re.search(r"(\d+)\s*[–\-:]\s*(\d+)", r.get(ks, "") or "") if ks else None
            if not m:
                continue
            fh, fa = m.group(1), m.group(2)
        d = (r[kd] or "")[:10]
        try:
            d = datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            continue
        sortie.append({"Date": d, "HomeTeam": r[kh].strip(), "AwayTeam": r[ka].strip(),
                       "FTHG": str(fh), "FTAG": str(fa)})
    return sortie

def prochains_cornerflick(html, slug, equipes, debut, fin):
    """Matchs à venir lus sur la page du championnat (liens /matches/<a>-vs-<b>-<slug>-<date>)."""
    noms = {slugifier(e): e for e in equipes}
    motif = re.compile(r'href="(?:https://cornerflick\.com)?/football/' + re.escape(slug) +
                       r'/matches/([a-z0-9\-]+?)-' + re.escape(slug) + r'-(\d{4}-\d{2}-\d{2})"[^>]*>(.*?)</a>', re.S)
    vus, sortie = set(), []
    for m in motif.finditer(html):
        paire, jour_iso, interieur = m.group(1), m.group(2), m.group(3)
        if "-vs-" not in paire or (jour_iso, paire) in vus:
            continue
        vus.add((jour_iso, paire))
        d = datetime.strptime(jour_iso, "%Y-%m-%d").date()
        if not (debut <= d <= fin):
            continue
        h, a = paire.split("-vs-", 1)
        heure = re.search(r"(\d{1,2}:\d{2})", re.sub(r"<[^>]+>", " ", interieur))
        sortie.append((d, heure.group(1).zfill(5) if heure else "",
                       noms.get(h, h.replace("-", " ").title()), noms.get(a, a.replace("-", " ").title())))
    return sortie

def heure_paris(d, heure, fuseau):
    if not heure:
        return ""
    dt = datetime.combine(d, datetime.strptime(heure, "%H:%M").time(), ZoneInfo(fuseau))
    return dt.astimezone(ZoneInfo("Europe/Paris")).strftime("%H:%M")

def construire_cornerflick(slug, nom, csv_texte, html, aujourdhui):
    played = parties(resultats_cornerflick(csv_texte))
    RES["cf"] = played
    equipes = sorted({r["HomeTeam"] for _, r, _, _ in played} | {r["AwayTeam"] for _, r, _, _ in played})
    sortie = []
    for d, heure, h, a in prochains_cornerflick(html, slug, equipes, aujourdhui, aujourdhui + timedelta(days=JOURS_AVANT)):
        e = {"date": d.isoformat(), "t": heure_paris(d, heure, CF_FUSEAU), "lg": nom, "h": h, "a": a,
             "cotes": {"h": None, "n": None, "a": None, "o25": None}}
        th, ta = matchs_equipe(played, h), matchs_equipe(played, a)
        if th and ta:
            sh, sa = stats(th, True), stats(ta, False)
            e["s"] = {"h": sh, "a": sa, "p": modele(sh, sa)}
        sortie.append(e)
    return sortie

def completer(matchs, nom):
    """Calcule les stats manquantes d'un championnat en rapprochant les noms d'équipes (Al Taawon = Al-Taawoun)
    et en prenant, pour chaque équipe, la source qui a le plus de matchs."""
    def jeux(equipe):
        meilleur = []
        for played in RES.values():
            p2 = []
            for d, r, fh, fa in played:
                r2 = dict(r)
                if squelette(r["HomeTeam"]) == squelette(equipe):
                    r2["HomeTeam"] = equipe
                if squelette(r["AwayTeam"]) == squelette(equipe):
                    r2["AwayTeam"] = equipe
                p2.append((d, r2, fh, fa))
            g = matchs_equipe(p2, equipe)
            if len(g) > len(meilleur):
                meilleur = g
        return meilleur
    for m in matchs:
        if m["lg"] == nom and "s" not in m:
            th, ta = jeux(m["h"]), jeux(m["a"])
            if th and ta:
                sh, sa = stats(th, True), stats(ta, False)
                m["s"] = {"h": sh, "a": sa, "p": modele(sh, sa)}
            else:
                print("Pas de statistiques pour", nom, m["h"], "-", m["a"], len(th), len(ta))

def squelette(nom):
    """Nom réduit à ses consonnes, pour reconnaître Al Taawon = Al-Taawoun."""
    import unicodedata
    s = unicodedata.normalize("NFD", nom).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(al|fc|sc|sfk|saudi|club)\b", "", s)
    return re.sub(r"[aeiou]", "", re.sub(r"[^a-z]", "", s))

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
    try:
        matchs += saudi(aujourdhui)
    except Exception as err:
        print("Saudi Pro League indisponible", err)
    matchs.sort(key=lambda e: (e["date"], e["t"]))
    for slug, nom in CORNERFLICK.items():
        try:
            cf = construire_cornerflick(slug, nom, telecharger(f"{CF_BASE}{slug}/results/season.csv"),
                                        telecharger(f"{CF_BASE}{slug}"), aujourdhui)
            # on garde les deux sources, sans doublon : un match est le même si la date et les noms
            # (sans voyelles ni « Al ») sont les mêmes. Pour un doublon, on garde la version qui a
            # des statistiques (forme, buts), sinon celle de Cornerflick.
            cle = lambda m: (m["date"], squelette(m["h"]), squelette(m["a"]))
            choisis = {}
            for m in cf + [m for m in matchs if m["lg"] == nom]:
                k = cle(m)
                if k not in choisis or ("s" in m and "s" not in choisis[k]):
                    choisis[k] = m
            matchs = [m for m in matchs if m["lg"] != nom] + list(choisis.values())
            completer(matchs, nom)
        except Exception as err:
            print("Cornerflick indisponible", slug, err)
    matchs.sort(key=lambda e: (e["date"], e["t"]))
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump({"maj": datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="minutes"),
                   "matchs": matchs}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(matchs), "matchs écrits")
