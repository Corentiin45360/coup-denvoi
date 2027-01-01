"""NBA joueurs : match par match de chaque joueur (points, rebonds, passes, 3 pts, interceptions, contres, minutes)
-> nba_joueurs.json
Source : API publique non documentée d'ESPN (site.api.espn.com), sans clé : scoreboard (liste des matchs) puis feuille de
match (« summary ») de chaque match terminé. Le robot garde tout en mémoire dans le fichier : après le premier lancement
il ne redemande que les matchs nouveaux.
Calcule aussi la défense de chaque équipe (ce qu'elle concède par poste) et le rythme (points totaux par match)."""
import json, os, time, urllib.error, urllib.request
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
SURNOMS = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE",
           "Mavericks": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GSW", "Rockets": "HOU", "Pacers": "IND",
           "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA", "Bucks": "MIL", "Timberwolves": "MIN",
           "Pelicans": "NOP", "Knicks": "NYK", "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Suns": "PHX",
           "Trail Blazers": "POR", "Kings": "SAC", "Spurs": "SAS", "Raptors": "TOR", "Jazz": "UTA", "Wizards": "WAS"}
ALIAS = {"NY": "NYK", "GS": "GSW", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA"}
STATS = ["pts", "reb", "ast", "p3", "st", "bl"]
# colonnes d'une ligne de match : [date, adversaire, domicile(1/0), minutes, pts, reb, ast, 3pts, stl, blk, tirs tentés, 3pts tentés, titulaire, id match]


def lire(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 statsco-robot", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


def abr(equipe):
    if not isinstance(equipe, dict):
        return None
    nom = equipe.get("displayName") or equipe.get("name") or ""
    for s, a in SURNOMS.items():
        if nom.endswith(s):
            return a
    a = str(equipe.get("abbreviation") or "").upper()
    return ALIAS.get(a, a) or None


def entier(x):
    try:
        return int(float(str(x).split(":")[0]))
    except (TypeError, ValueError):
        return 0


def paire(x):
    """« 3-8 » -> (3, 8)"""
    try:
        a, b = str(x).split("-")
        return int(a), int(b)
    except (TypeError, ValueError):
        return 0, 0


def groupe(pos):
    p = (pos or "").upper()
    if p in ("PG", "SG", "G"):
        return "G"
    if p in ("SF", "PF", "F"):
        return "F"
    if p in ("C", "FC", "CF"):
        return "C"
    return "F"


def jour_et(iso):
    """Date ESPN (UTC) -> date du match en heure de New York, comme le reste du site."""
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return d.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return str(iso)[:10]


def lire_boite(summary, ev):
    """Feuille de match ESPN -> liste de (id joueur, nom, équipe, poste, adversaire, domicile, ligne) pour un match."""
    comp = ev["competitions"][0]
    eq = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    ab = {k: abr(v.get("team")) for k, v in eq.items()}
    ids = {str(v.get("team", {}).get("id")): k for k, v in eq.items()}
    d = jour_et(ev.get("date") or comp.get("date") or "")
    out = []
    for bloc in (summary.get("boxscore") or {}).get("players", []):
        k = ids.get(str(bloc.get("team", {}).get("id")))
        if k not in ab:
            continue
        mon = ab[k]
        adv = ab["away" if k == "home" else "home"]
        if not (mon and adv):
            continue
        for st in bloc.get("statistics", []):
            lab = [str(x).upper() for x in (st.get("labels") or st.get("names") or [])]
            ix = {l: i for i, l in enumerate(lab)}
            for a in st.get("athletes", []):
                v = a.get("stats") or []
                if a.get("didNotPlay") or not v:
                    continue
                g = lambda l: v[ix[l]] if l in ix and ix[l] < len(v) else None
                mn = entier(g("MIN"))
                if mn <= 0:
                    continue
                th, ta = paire(g("3PT"))
                fm, fa = paire(g("FG"))
                ath = a.get("athlete") or {}
                pid = str(ath.get("id") or "")
                if not pid:
                    continue
                pos = (ath.get("position") or {}).get("abbreviation") or ""
                out.append((pid, ath.get("displayName") or ath.get("shortName") or pid, mon, pos, adv,
                            1 if k == "home" else 0,
                            [d, adv, 1 if k == "home" else 0, mn, entier(g("PTS")), entier(g("REB")), entier(g("AST")),
                             th, entier(g("STL")), entier(g("BLK")), fa, ta, 1 if a.get("starter") else 0, str(ev.get("id"))]))
    return out


def defense(joueurs):
    """Ce que chaque équipe concède, par match et par poste (G/F/C) : moyenne des totaux de l'adversaire + rythme."""
    par_match = {}  # (id match, équipe qui défend) -> {'G': [6 stats], 'F':…, 'C':…, 'tot': pts}
    for j in joueurs.values():
        gr = groupe(j["p"])
        for g in j["g"]:
            cle = (g[13], g[1], g[0])
            x = par_match.setdefault(cle, {"G": [0] * 6, "F": [0] * 6, "C": [0] * 6, "pts": 0, "min": 0})
            for k, idx in enumerate((4, 5, 6, 7, 8, 9)):
                x[gr][k] += g[idx]
            x["pts"] += g[4]
    sortie = {}
    for (gid, defenseur, d), x in par_match.items():
        s = sortie.setdefault(defenseur, {"n": 0, "G": [0] * 6, "F": [0] * 6, "C": [0] * 6, "pts": 0, "enc": 0})
        s["n"] += 1
        for gr in "GFC":
            for k in range(6):
                s[gr][k] += x[gr][k]
        s["pts"] += x["pts"]
    # points marqués par équipe -> rythme : total des deux équipes
    marque = {}
    for (gid, defenseur, d), x in par_match.items():
        marque.setdefault(gid, {})[defenseur] = x["pts"]  # points encaissés par « defenseur »
    for gid, v in marque.items():
        if len(v) == 2:
            a, b = list(v)
            for t, o in ((a, b), (b, a)):
                sortie[t]["enc"] += v[t]
    res = {}
    for t, s in sortie.items():
        n = max(1, s["n"])
        res[t] = {"n": s["n"], "pts": round(s["pts"] / n, 1),
                  **{gr: [round(v / n, 2) for v in s[gr]] for gr in "GFC"}}
    return res


def principal():
    now = datetime.now(ZoneInfo("Europe/Paris"))
    et = datetime.now(ZoneInfo("America/New_York")).date()
    saison = now.year if now.month >= 8 else now.year - 1
    try:
        anc = json.load(open("nba_joueurs.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    if anc.get("saison") != saison:
        anc = {}
    joueurs = anc.get("joueurs", {})
    faits = set(anc.get("faits", []))
    erreurs, diag = [], []
    labels_vus = ""
    requetes = 0
    premier = not faits
    debut = date(saison, 10, 15) if premier else et - timedelta(days=5)
    jour = debut
    nouveaux = 0
    a_venir = {}
    while jour <= et + timedelta(days=7):
        try:
            data = lire(BASE + "scoreboard?dates=" + jour.strftime("%Y%m%d"))
            requetes += 1
            time.sleep(0.25)
        except Exception as err:
            erreurs.append(f"scoreboard {jour} : {err}")
            jour += timedelta(days=1)
            if len(erreurs) >= 8:
                break
            continue
        for ev in data.get("events", []):
            try:
                tp = ((ev.get("season") or {}).get("type"))
                if tp not in (2, 3, None):
                    continue
                comp = ev["competitions"][0]
                eq = {c.get("homeAway"): c for c in comp.get("competitors", [])}
                h, a = abr(eq["home"]["team"]), abr(eq["away"]["team"])
                fini = bool(((ev.get("status") or {}).get("type") or {}).get("completed"))
                if not fini:
                    if jour >= et - timedelta(days=1) and h and a:
                        a_venir[f"{jour_et(ev.get('date') or '')}|{h}|{a}"] = 1
                    continue
                gid = str(ev.get("id"))
                if gid in faits:
                    continue
                s = lire(BASE + "summary?event=" + gid)
                requetes += 1
                time.sleep(0.25)
                if not labels_vus:
                    try:
                        labels_vus = ",".join(s["boxscore"]["players"][0]["statistics"][0]["labels"])
                    except Exception:
                        labels_vus = "?"
                lignes = lire_boite(s, ev)
                if not lignes:
                    continue
                for pid, nom, eqp, pos, adv, dom, ligne in lignes:
                    j = joueurs.setdefault(pid, {"n": nom, "t": eqp, "p": pos, "g": []})
                    j["n"], j["t"] = nom, eqp
                    if pos:
                        j["p"] = pos
                    j["g"].append(ligne)
                faits.add(gid)
                nouveaux += 1
            except Exception as err:
                erreurs.append(f"match {ev.get('id')} : {err}")
        jour += timedelta(days=1)
    # tri chronologique, équipe actuelle = équipe du dernier match
    for j in joueurs.values():
        j["g"].sort(key=lambda g: (g[0], g[13]))
    joueurs = {k: v for k, v in joueurs.items() if v["g"]}
    df = defense(joueurs)
    diag.append(f"{requetes} requêtes, {nouveaux} matchs ajoutés, {len(faits)} matchs en mémoire, {len(joueurs)} joueurs")
    diag.append("colonnes de la feuille de match : " + labels_vus)
    for e in erreurs[:10]:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("nba_joueurs.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": saison, "source": "ESPN", "erreurs": erreurs[:10],
                   "diag": diag, "faits": sorted(faits), "def": df, "joueurs": joueurs},
                  f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    principal()
