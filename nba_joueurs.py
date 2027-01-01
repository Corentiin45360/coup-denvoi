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
                         1 if str(p.get("starter")) in ("1", "True", "true") else 0, g["id"]]))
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
    requetes, nouveaux, vus = 0, 0, ""
    jeux = []
    try:
        cal = lire(SCHEDULE, essais=2, delai=60)
        requetes += 1
        for jd in (cal.get("leagueSchedule") or {}).get("gameDates", []):
            for g in jd.get("games", []):
                gid = str(g.get("gameId") or "")
                if gid[:3] not in ("002", "004", "005") or g.get("gameStatus") != 3:
                    continue
                dt = str(g.get("gameDateEst") or jd.get("gameDate") or "")
                dt = dt[:10] if dt[4:5] == "-" else datetime.strptime(dt.split(" ")[0], "%m/%d/%Y").date().isoformat()
                if dt < f"{saison}-08-01" or dt > et.isoformat():
                    continue
                jeux.append({"id": gid, "date": dt})
        jeux.sort(key=lambda g: (g["date"], g["id"]))
        diag.append(f"calendrier : {len(jeux)} matchs terminés cette saison")
    except Exception as err:
        diag.append(f"calendrier indisponible ({err}) : lecture des matchs par numéro")
        yy = str(saison)[2:]
        jeux = [{"id": f"002{yy}{n:05d}", "date": None} for n in range(1, 1231)]
    manques = 0
    for g in jeux:
        if g["id"] in faits:
            continue
        try:
            box = lire(BOX + f"boxscore_{g['id']}.json", essais=2, delai=40)
            requetes += 1
            time.sleep(0.2)
            lignes = lire_boite(box, g)
            if not lignes:
                manques += 1
                if g["date"] is None and manques >= 10:
                    break
                continue
            manques = 0
            for pid, nom, eqp, pos, adv, dom, ligne in lignes:
                j = joueurs.setdefault(pid, {"n": nom, "t": eqp, "p": pos, "g": []})
                j["n"], j["t"] = nom, eqp
                if pos:
                    j["p"] = pos
                j["g"].append(ligne)
            faits.add(g["id"])
            nouveaux += 1
        except urllib.error.HTTPError as err:
            manques += 1
            if err.code != 404:
                erreurs.append(f"match {g['id']} : HTTP {err.code}")
            if g["date"] is None and manques >= 10:
                break
            if len(erreurs) >= 5 and not nouveaux:
                break
        except Exception as err:
            erreurs.append(f"match {g['id']} : {err}")
            if len(erreurs) >= 5 and not nouveaux:
                break
    # tri chronologique, équipe actuelle = équipe du dernier match
    for j in joueurs.values():
        j["g"].sort(key=lambda g: (g[0], g[13]))
    joueurs = {k: v for k, v in joueurs.items() if v["g"]}
    df = defense(joueurs)
    diag.append(f"{requetes} requêtes, {nouveaux} matchs ajoutés, {len(faits)} matchs en mémoire, {len(joueurs)} joueurs")
    for e in erreurs[:10]:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("nba_joueurs.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": saison, "source": "NBA.com", "erreurs": erreurs[:10],
                   "diag": diag, "faits": sorted(faits), "def": df, "joueurs": joueurs},
                  f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    principal()
