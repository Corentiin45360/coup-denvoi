"""NBA joueurs : match par match de chaque joueur (points, rebonds, passes, 3 pts, interceptions, contres, minutes)
-> nba_joueurs.json
Source : données publiques de NBA.com (cdn.nba.com), sans clé : calendrier de la saison puis feuille de match de chaque
match terminé. (ESPN refusait l'accès depuis GitHub : erreur 403.) Le robot garde tout en mémoire dans le fichier : après le premier lancement
il ne redemande que les matchs nouveaux.
Calcule aussi la défense de chaque équipe (ce qu'elle concède par poste) et le rythme (points totaux par match)."""
import json, os, time, urllib.error, urllib.request
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

SCHEDULE = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
BOX = "https://cdn.nba.com/static/json/liveData/boxscore/"
SURNOMS = {"Hawks": "ATL", "Celtics": "BOS", "Nets": "BKN", "Hornets": "CHA", "Bulls": "CHI", "Cavaliers": "CLE",
           "Mavericks": "DAL", "Nuggets": "DEN", "Pistons": "DET", "Warriors": "GSW", "Rockets": "HOU", "Pacers": "IND",
           "Clippers": "LAC", "Lakers": "LAL", "Grizzlies": "MEM", "Heat": "MIA", "Bucks": "MIL", "Timberwolves": "MIN",
           "Pelicans": "NOP", "Knicks": "NYK", "Thunder": "OKC", "Magic": "ORL", "76ers": "PHI", "Suns": "PHX",
           "Trail Blazers": "POR", "Kings": "SAC", "Spurs": "SAS", "Raptors": "TOR", "Jazz": "UTA", "Wizards": "WAS"}
ALIAS = {"NY": "NYK", "GS": "GSW", "SA": "SAS", "NO": "NOP", "UTAH": "UTA", "WSH": "WAS", "PHO": "PHX", "BRK": "BKN", "CHO": "CHA"}
STATS = ["pts", "reb", "ast", "p3", "st", "bl"]
# colonnes d'une ligne de match : [date, adversaire, domicile(1/0), minutes, pts, reb, ast, 3pts, stl, blk, tirs tentés, 3pts tentés, titulaire, id match]


def lire(url, essais=3, delai=90):
    req = urllib.request.Request(url, headers={"User-Agent": "statsco-robot", "Accept": "application/json"})
    for k in range(essais):
        try:
            with urllib.request.urlopen(req, timeout=delai) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code in (403, 404) or k == essais - 1:
                raise
        except Exception:
            if k == essais - 1:
                raise
        time.sleep(3)


def abr(equipe):
    if not isinstance(equipe, dict):
        return None
    nom = equipe.get("displayName") or equipe.get("name") or ""
    for s, a in SURNOMS.items():
        if nom.endswith(s):
            return a
    a = str(equipe.get("teamTricode") or equipe.get("abbreviation") or "").upper()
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


GR = ("PG", "SG", "SF", "PF", "C")
FIN = {"PG": "PG", "SG": "SG", "SF": "SF", "PF": "PF", "C": "C", "G": "SG", "GF": "SG", "G-F": "SG", "F": "SF", "FC": "PF",
       "F-C": "PF", "CF": "C", "C-F": "C", "PG-SG": "PG", "SG-PG": "SG", "SG-SF": "SG", "SF-SG": "SF", "SF-PF": "SF", "PF-SF": "PF",
       "PF-C": "PF", "C-PF": "C"}


def cl(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def score(j):
    """Poste sur une échelle continue : 1 = meneur, 2 = arrière, 3 = ailier, 4 = ailier fort, 5 = pivot.
    Combine la taille (effectifs ESPN, si disponible), le poste ESPN (G / F / C) et les stats aux 36 minutes."""
    fin = (j.get("p5") or "").upper()
    p = (j.get("p5") or j.get("p") or "").upper()
    base = FIN.get(p, "SF")
    g = j.get("g") or []
    mn = sum(x[3] for x in g)
    if mn >= 150:
        a, r, b = (sum(x[i] for x in g) / mn * 36 for i in (6, 5, 9))
    else:
        a, r, b = 3.5, 5.5, 0.6
    if base in ("PG", "SG"):
        st = 1 + 1.6 * (1 - cl(a / 8))            # beaucoup de passes -> meneur
    elif base == "C":
        st = 4.5 + 0.5 * cl((r - 8) / 6)
    else:
        st = 2.7 + 2.0 * cl((r - 4) / 8) + 0.4 * cl((b - 0.5) / 2) - 0.5 * cl((a - 3) / 5)
    st = cl(st, 1, 5)
    ht = j.get("ht")
    if ht and 60 < ht < 95:
        sh = 1 + 4 * cl((ht - 73) / 11)            # 1,85 m -> 1 ; 2,13 m -> 5
        st = 0.55 * sh + 0.45 * st
    if fin in ("PG", "SG", "SF", "PF", "C"):
        st = 0.5 * st + 0.5 * (GR.index(fin) + 1)
    return cl(st, 1, 5)


def poids(j):
    """Répartition du joueur entre les deux postes voisins : un 2,3 compte 70 % arrière et 30 % ailier."""
    s = score(j)
    lo = min(4, int(s))
    f = s - lo
    return {GR[lo - 1]: 1 - f, GR[lo]: f}


def groupe(j):
    return GR[int(round(score(j))) - 1]


def postes(base, erreurs):
    """Poste précis (PG, SG, SF, PF, C) de chaque joueur, depuis les effectifs ESPN."""
    out = {}
    try:
        t = lire(base + "teams", essais=2, delai=30)
        ids = [x["team"]["id"] for x in t["sports"][0]["leagues"][0]["teams"]]
    except Exception as err:
        erreurs.append(f"liste des équipes : {err}")
        return out
    for tid in ids:
        try:
            r = lire(base + f"teams/{tid}/roster", essais=2, delai=30)
            time.sleep(0.2)
            eq = abr(r.get("team")) or ""
            for a in r.get("athletes") or []:
                for x in (a.get("items") if isinstance(a, dict) and "items" in a else [a]):
                    ab = str((x.get("position") or {}).get("abbreviation") or "").upper()
                    if x.get("id") and ab:
                        out[str(x["id"])] = (ab, x.get("height"), eq)
        except Exception as err:
            erreurs.append(f"effectif {tid} : {err}")
    return out


def jour_et(iso):
    """Date ESPN (UTC) -> date du match en heure de New York, comme le reste du site."""
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return d.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return str(iso)[:10]


def minutes(x):
    """« PT36M30.00S » -> 36 (entier) ; vide -> 0"""
    import re
    m = re.match(r"PT(?:(\d+)M)?(?:([\d.]+)S)?", str(x or ""))
    if not m:
        return entier(x)
    return int(m.group(1) or 0) + (1 if float(m.group(2) or 0) >= 30 else 0)


def lire_boite(box, g):
    """Feuille de match NBA.com -> [(id joueur, nom, équipe, poste, adversaire, domicile, ligne)]"""
    jeu = box.get("game") or {}
    h, a = jeu.get("homeTeam") or {}, jeu.get("awayTeam") or {}
    th, ta = abr(h), abr(a)
    d = g.get("date") or str(jeu.get("gameEt") or jeu.get("gameTimeUTC") or "")[:10]
    if jeu.get("gameStatus") not in (None, 3):
        return []
    out = []
    for eq, mon, adv, dom in ((h, th, ta, 1), (a, ta, th, 0)):
        if not (mon and adv):
            continue
        for p in eq.get("players", []):
            s = p.get("statistics") or {}
            mn = minutes(s.get("minutes"))
            if mn <= 0:
                continue
            pid = str(p.get("personId") or "")
            if not pid:
                continue
            nom = p.get("name") or ((p.get("firstName") or "") + " " + (p.get("familyName") or "")).strip() or pid
            out.append((pid, nom, mon, p.get("position") or "", adv, dom,
                        [d, adv, dom, mn, entier(s.get("points")), entier(s.get("reboundsTotal")), entier(s.get("assists")),
                         entier(s.get("threePointersMade")), entier(s.get("steals")), entier(s.get("blocks")),
                         entier(s.get("fieldGoalsAttempted")), entier(s.get("threePointersAttempted")),
                         1 if str(p.get("starter")) in ("1", "True", "true") else 0, g["id"], entier(s.get("fieldGoalsMade"))]))
    return out


def defense(joueurs, debut_s="0000"):
    """Ce que chaque équipe concède, par match et par poste (PG, SG, SF, PF, C) : moyenne des totaux de l'adversaire + rythme.
    Chaque joueur est réparti entre ses deux postes voisins (voir poids())."""
    par_match = {}  # (id match, équipe qui défend) -> {'G': [6 stats], 'F':…, 'C':…, 'tot': pts}
    for j in joueurs.values():
        pw = poids(j)
        for g in j["g"]:
            if g[0] < debut_s:
                continue
            cle = (g[13], g[1], g[0])
            x = par_match.setdefault(cle, {g_: [0] * 8 for g_ in GR} | {"pts": 0, "min": 0})
            for gr, w in pw.items():
                for k, idx in enumerate((4, 5, 6, 7, 8, 9)):
                    x[gr][k] += w * g[idx]
                x[gr][6] += w * (g[14] if len(g) > 14 else 0)
                x[gr][7] += w * g[10]
            x["pts"] += g[4]
    sortie = {}
    for (gid, defenseur, d), x in par_match.items():
        s = sortie.setdefault(defenseur, {"n": 0, "pts": 0, "enc": 0} | {g: [0] * 8 for g in GR})
        s["n"] += 1
        for gr in GR:
            for k in range(8):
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
                sortie[t]["pf"] = sortie[t].get("pf", 0) + v[o]
                sortie[t]["np"] = sortie[t].get("np", 0) + 1
    res = {}
    for t, s in sortie.items():
        n = max(1, s["n"])
        npair = s.get("np", 0)
        res[t] = {"n": s["n"], "pts": round(s["pts"] / n, 1),
                  "tot": round((s["enc"] + s.get("pf", 0)) / npair, 1) if npair else None,  # total moyen des matchs de l'équipe
                  **{gr: [round(v / n, 2) for v in s[gr][:6]] + [round(100 * s[gr][6] / s[gr][7], 1) if s[gr][7] else None] for gr in GR}}
    return res


ESPN = ["https://site.api.espn.com/apis/site/v2/sports/basketball/nba/",
        "https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/"]


def lire_boite_espn(summary, ev):
    """Feuille de match ESPN -> même format que lire_boite."""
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
        mon, adv = ab[k], ab["away" if k == "home" else "home"]
        if not (mon and adv):
            continue
        dom = 1 if k == "home" else 0
        for st in bloc.get("statistics", []):
            lab = [str(x).upper() for x in (st.get("labels") or st.get("names") or [])]
            ix = {l: i for i, l in enumerate(lab)}
            for a in st.get("athletes", []):
                v = a.get("stats") or []
                if a.get("didNotPlay") or not v:
                    continue
                g = lambda l: v[ix[l]] if l in ix and ix[l] < len(v) else None
                mn = entier(g("MIN"))
                ath = a.get("athlete") or {}
                pid = str(ath.get("id") or "")
                if mn <= 0 or not pid:
                    continue
                th, ta = paire(g("3PT"))
                fm, fa = paire(g("FG"))
                out.append((pid, ath.get("displayName") or pid, mon, (ath.get("position") or {}).get("abbreviation") or "", adv, dom,
                            [d, adv, dom, mn, entier(g("PTS")), entier(g("REB")), entier(g("AST")), th, entier(g("STL")),
                             entier(g("BLK")), fa, ta, 1 if a.get("starter") else 0, "e" + str(ev.get("id")), fm]))
    return out


def ajouter(joueurs, lignes):
    for pid, nom, eqp, pos, adv, dom, ligne in lignes:
        j = joueurs.setdefault(pid, {"n": nom, "t": eqp, "p": pos, "g": []})
        j["n"] = nom
        if not j["g"] or ligne[0] >= max(x[0] for x in j["g"]):  # l'équipe = celle du match le plus récent
            j["t"] = eqp
        if pos:
            j["p"] = pos
        j["g"].append(ligne)


def collecte_espn(base, joueurs, faits, debut, fin, erreurs):
    jour = debut
    req = nouveaux = 0
    while jour <= fin:
        try:
            data = lire(base + "scoreboard?dates=" + jour.strftime("%Y%m%d"), essais=2, delai=30)
            req += 1
            time.sleep(0.25)
        except Exception as err:
            erreurs.append(f"scoreboard {jour} : {err}")
            if len(erreurs) >= 6 and not nouveaux:
                break
            jour += timedelta(days=1)
            continue
        for ev in data.get("events", []):
            try:
                if (ev.get("season") or {}).get("type") not in (2, 3, None):
                    continue
                if not ((ev.get("status") or {}).get("type") or {}).get("completed"):
                    continue
                gid = "e" + str(ev.get("id"))
                if gid in faits:
                    continue
                s = lire(base + "summary?event=" + gid[1:], essais=2, delai=30)
                req += 1
                time.sleep(0.25)
                lignes = lire_boite_espn(s, ev)
                if lignes:
                    ajouter(joueurs, lignes)
                    faits.add(gid)
                    nouveaux += 1
            except Exception as err:
                erreurs.append(f"match {ev.get('id')} : {err}")
        jour += timedelta(days=1)
    return req, nouveaux


def collecte_nba(joueurs, faits, saison, et, erreurs, diag):
    req = nouveaux = 0
    jeux = []
    try:
        cal = lire(SCHEDULE, essais=1, delai=45)
        req += 1
        for jd in (cal.get("leagueSchedule") or {}).get("gameDates", []):
            for g in jd.get("games", []):
                gid = str(g.get("gameId") or "")
                if gid[:3] not in ("002", "004", "005") or g.get("gameStatus") != 3:
                    continue
                dt = str(g.get("gameDateEst") or jd.get("gameDate") or "")
                dt = dt[:10] if dt[4:5] == "-" else datetime.strptime(dt.split(" ")[0], "%m/%d/%Y").date().isoformat()
                if f"{saison}-08-01" <= dt <= et.isoformat():
                    jeux.append({"id": gid, "date": dt})
        jeux.sort(key=lambda g: (g["date"], g["id"]))
        diag.append(f"NBA.com : calendrier de {len(jeux)} matchs terminés")
    except Exception as err:
        diag.append(f"NBA.com : calendrier indisponible ({err}), lecture des matchs par numéro")
        yy = str(saison)[2:]
        jeux = [{"id": f"002{yy}{n:05d}", "date": None} for n in range(1, 1231)]
    manques = 0
    for g in jeux:
        if g["id"] in faits:
            continue
        try:
            box = lire(BOX + f"boxscore_{g['id']}.json", essais=1, delai=25)
            req += 1
            time.sleep(0.2)
            lignes = lire_boite(box, g)
            if not lignes:
                manques += 1
                if g["date"] is None and manques >= 10:
                    break
                continue
            manques = 0
            ajouter(joueurs, lignes)
            faits.add(g["id"])
            nouveaux += 1
        except urllib.error.HTTPError as err:
            manques += 1
            if err.code != 404:
                erreurs.append(f"match {g['id']} : HTTP {err.code}")
            if (g["date"] is None and manques >= 10) or (len(erreurs) >= 4 and not nouveaux):
                break
        except Exception as err:
            erreurs.append(f"match {g['id']} : {err}")
            if len(erreurs) >= 4 and not nouveaux:
                break
    return req, nouveaux


def principal():
    now = datetime.now(ZoneInfo("Europe/Paris"))
    et = datetime.now(ZoneInfo("America/New_York")).date()
    saison = now.year if now.month >= 8 else now.year - 1
    try:
        anc = json.load(open("nba_joueurs.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    if anc.get("saison") != saison or anc.get("v") != 2:
        anc = {}
    joueurs = anc.get("joueurs", {})
    faits = set(anc.get("faits", []))
    erreurs, diag = [], []
    requetes = nouveaux = 0
    source = ""
    prec = bool(anc.get("prec"))
    # 1) ESPN (deux adresses), 2) NBA.com : on prend la première qui répond, sans aucun en-tête de navigateur
    for base in ESPN:
        try:
            lire(base + "scoreboard?dates=" + et.strftime("%Y%m%d"), essais=1, delai=20)
            source = "ESPN"
            diag.append("ESPN répond : " + base.split("/apis")[0])
            debut = date(saison, 10, 15) if not any(f.startswith("e") and f for f in faits) else et - timedelta(days=5)
            requetes, nouveaux = collecte_espn(base, joueurs, faits, debut, et, erreurs)
            # saison précédente (une seule fois) : sert à compléter les 10 derniers matchs des joueurs qui ont peu joué
            if not anc.get("prec"):
                r2, n2 = collecte_espn(base, joueurs, faits, date(saison - 1, 10, 15), date(saison, 7, 15), erreurs)
                requetes += r2
                prec = n2 > 200
                diag.append(f"saison précédente : {n2} matchs lus")
            else:
                prec = True
            pos5 = postes(base, erreurs)
            for pid, (ab, ht, eq) in pos5.items():
                if pid in joueurs:
                    joueurs[pid]["p5"] = ab
                    if eq:  # équipe actuelle d'après l'effectif (corrige les joueurs transférés)
                        joueurs[pid]["t"] = eq
                    try:
                        joueurs[pid]["ht"] = float(ht) if ht else None
                    except (TypeError, ValueError):
                        pass
            diag.append(f"postes ESPN : {sum(1 for j in joueurs.values() if j.get('p5'))} joueurs, tailles : {sum(1 for j in joueurs.values() if j.get('ht'))} sur {len(joueurs)}")
            break
        except Exception as err:
            diag.append(f"ESPN {base.split('/apis')[0].replace('https://', '')} : {err}")
    if not source:
        source = "NBA.com"
        requetes, nouveaux = collecte_nba(joueurs, faits, saison, et, erreurs, diag)
    # tri chronologique, équipe actuelle = équipe du dernier match
    for j in joueurs.values():
        j["g"].sort(key=lambda g: (g[0], g[13]))
    joueurs = {k: v for k, v in joueurs.items() if v["g"]}
    debut_s = f"{saison}-08-01"
    for j in joueurs.values():  # de la saison précédente, on ne garde que les 12 derniers matchs de chaque joueur
        vieux = [g for g in j["g"] if g[0] < debut_s][-12:]
        j["g"] = vieux + [g for g in j["g"] if g[0] >= debut_s]
    for j in joueurs.values():
        j["pos"] = groupe(j)
    df = defense(joueurs, debut_s)
    diag.append(f"source {source} : {requetes} requêtes, {nouveaux} matchs ajoutés, {len(faits)} matchs en mémoire, {len(joueurs)} joueurs")
    for e in erreurs[:10]:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("nba_joueurs.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": saison, "source": source, "erreurs": erreurs[:10],
                   "v": 2, "prec": prec, "diag": diag, "faits": sorted(faits), "def": df, "joueurs": joueurs},
                  f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    principal()
