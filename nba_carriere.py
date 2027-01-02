"""Carrière de chaque joueur NBA face à chaque équipe (pour le H2H « carrière »).

Lit nba_joueurs.json (liste des joueurs), puis va chercher sur ESPN le journal de matchs de chaque saison passée.
Les saisons passées ne changent plus : elles sont gardées dans nba_carriere.json et ne sont lues qu'une fois.
Le robot travaille par petits paquets (BUDGET requêtes par passage) : la carrière se remplit en quelques jours.
La saison en cours vient de nba_joueurs.json, le site assemble les deux.
"""
import json
import os
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from nba_joueurs import ALIAS, lire

HOTES = ["https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/",
         "https://site.api.espn.com/apis/common/v3/sports/basketball/nba/"]
ANCIENS = {"NJ": "BKN", "NJN": "BKN", "SEA": "OKC", "NOH": "NOP", "NOK": "NOP", "VAN": "MEM", "GS": "GSW", "CHH": "CHA"}
BUDGET = int(os.environ.get("CARRIERE_BUDGET", "1500"))
PREMIERE = 2004  # saison ESPN (année de fin) la plus ancienne qu'on remonte


def abrev(a):
    a = str(a or "").upper()
    return ANCIENS.get(a) or ALIAS.get(a, a)


def paire(v):
    try:
        a, b = str(v).split("-")
        return int(float(a)), int(float(b))
    except (ValueError, TypeError):
        return 0, 0


def nombre(v):
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return 0


def lire_journal(data):
    """Journal ESPN d'un joueur pour une saison -> {adversaire: [[date, dom, min, pts, reb, ast, 3m, stl, blk, fga, fgm, 3a]]}"""
    noms = data.get("names") or data.get("labels") or []
    idx = {n: i for i, n in enumerate(noms)}

    def val(stats, *cles):
        for c in cles:
            if c in idx and idx[c] < len(stats):
                return stats[idx[c]]
        return None

    evs = data.get("events") or {}
    out, n = {}, 0
    for st in data.get("seasonTypes") or []:
        nom = str(st.get("displayName") or "").lower()
        if "pre" in nom or "play-in" in nom:
            continue
        for cat in st.get("categories") or []:
            for e in cat.get("events") or []:
                info = evs.get(str(e.get("eventId"))) or {}
                stats = e.get("stats") or []
                opp = abrev((info.get("opponent") or {}).get("abbreviation"))
                date = str(info.get("gameDate") or "")[:10]
                pts = val(stats, "points")
                if not opp or not date or pts in (None, ""):
                    continue
                fgm, fga = paire(val(stats, "fieldGoalsMade-fieldGoalsAttempted"))
                tpm, tpa = paire(val(stats, "threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
                mn = nombre(val(stats, "minutes"))
                if mn <= 0:
                    continue
                dom = 0 if str(info.get("atVs")) == "@" else 1
                out.setdefault(opp, []).append([date, dom, mn, nombre(pts), nombre(val(stats, "totalRebounds", "rebounds")),
                                                nombre(val(stats, "assists")), tpm, nombre(val(stats, "steals")),
                                                nombre(val(stats, "blocks")), fga, fgm, tpa])
                n += 1
    return out, n


def principal():
    now = datetime.now(ZoneInfo("Europe/Paris"))
    try:
        base = json.load(open("nba_joueurs.json", encoding="utf-8"))
    except (OSError, ValueError):
        print("nba_joueurs.json introuvable")
        return
    saison = base.get("saison") or (now.year if now.month >= 8 else now.year - 1)
    try:
        car = json.load(open("nba_carriere.json", encoding="utf-8"))
    except (OSError, ValueError):
        car = {}
    fiches = car.get("j", {})
    diag, erreurs = [], []
    # équipes qui jouent dans les 3 prochains jours : leurs joueurs passent en premier
    bientot = set()
    try:
        auj = datetime.now(ZoneInfo("America/New_York")).date()
        for m in json.load(open("nba.json", encoding="utf-8")).get("matchs", []):
            if m.get("s") != "final" and str(auj) <= str(m.get("d")) <= str(auj + timedelta(days=3)):
                bientot.update([m.get("h"), m.get("a")])
    except (OSError, ValueError):
        pass
    # joueurs utiles : ceux qui ont de vraies minutes, les plus utilisés d'abord
    cand = []
    for pid, j in base.get("joueurs", {}).items():
        g = j.get("g") or []
        r = g[-10:]
        if len(g) >= 3 and r and sum(x[3] for x in r) / len(r) >= 10:
            cand.append((0 if j.get("t") in bientot else 1, -sum(x[3] for x in r) / len(r), pid))
    cand.sort()
    requetes = ok = 0
    hote = None
    for _, _, pid in cand:
        f = fiches.setdefault(pid, {"s": [], "fin": False, "o": {}})
        if f["fin"]:
            continue
        vides = 0
        y = saison  # saison ESPN = année de fin : la saison qui vient de se terminer = saison (ex. 2026 pour 2025-26)
        while y >= PREMIERE and not f["fin"]:
            if y in f["s"]:
                y -= 1
                continue
            if requetes >= BUDGET:
                break
            data = None
            for h in ([hote] if hote else HOTES):
                try:
                    data = lire(h + f"athletes/{pid}/gamelog?season={y}", essais=1, delai=25)
                    hote = h
                    break
                except Exception as err:
                    derniere = err
            requetes += 1
            if data is None:
                erreurs.append(f"{pid} {y} : {derniere}")
                if requetes >= 5 and ok == 0:
                    diag.append("ESPN ne répond pas : arrêt")
                    requetes = BUDGET
                break
            ok += 1
            time.sleep(0.15)
            par_opp, n = lire_journal(data)
            f["s"].append(y)
            if n == 0:
                vides += 1
                if vides >= 2:
                    f["fin"] = True
            else:
                vides = 0
                for o, rows in par_opp.items():
                    f["o"].setdefault(o, []).extend(rows)
            y -= 1
        if requetes >= BUDGET:
            break
    # une saison « fin » = le joueur n'a plus de saison plus ancienne ; on déduplique et on trie
    for f in fiches.values():
        for o, rows in f["o"].items():
            vu = {}
            for r in rows:
                vu[r[0]] = r
            f["o"][o] = sorted(vu.values())
    faits = sum(1 for f in fiches.values() if f["fin"])
    diag.append(f"carrière : {requetes} requêtes ({ok} réussies), {faits} joueurs complets sur {len(cand)}, {len(bientot)} équipes prioritaires")
    for e in erreurs[:8]:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("nba_carriere.json", "w", encoding="utf-8") as fh:
        json.dump({"maj": now.isoformat(timespec="minutes"), "v": 1, "saison": saison, "diag": diag,
                   "erreurs": erreurs[:8], "j": fiches}, fh, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    principal()
