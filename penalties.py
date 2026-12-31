"""Penalties sifflés par arbitre -> penalties.json
On croise deux pages publiques : l'arbitre de chaque match (CSV football-data.co.uk) et les penalties de
chaque match (pages Understat, 5 grands championnats). Les résultats sont gardés en mémoire dans
penalties.json : chaque lancement n'analyse que les nouveaux matchs (LIMITE par lancement)."""
import json, time
from datetime import datetime
from zoneinfo import ZoneInfo
import csv, io
import faits, joueurs

DIV = {"Premier League": "E0", "La Liga": "SP1", "Bundesliga": "D1", "Serie A": "I1", "Ligue 1": "F1"}
LIMITE = 250

def faits_nom(n):
    return str(n).split()[-1].lower()

def arbitres_fd(div, code):
    rows = csv.DictReader(io.StringIO(faits.telecharger(f"{faits.BASE}mmz4281/{code}/{div}.csv")))
    return {(r["HomeTeam"], r["AwayTeam"]): r["Referee"].strip() for r in rows
            if r.get("HomeTeam") and (r.get("Referee") or "").strip()}


# ---------- Voie 1 : API gratuite football-data.org (clé gratuite dans FOOTBALL_DATA_TOKEN) ----------
import os, urllib.error, urllib.request
LIMITE_API = 80
CODES_API = {"Premier League": "PL", "La Liga": "PD", "Bundesliga": "BL1", "Serie A": "SA", "Ligue 1": "FL1"}

def appel_api(token, chemin):
    req = urllib.request.Request("https://api.football-data.org/v4/" + chemin,
                                 headers={"X-Auth-Token": token, "X-Unfold-Goals": "true"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))

def via_api(token, annee, cache, desig):
    """1) une requête par championnat : matchs terminés avec arbitre (et buts si l'API les donne dans la liste) ;
    2) sinon, le détail de chaque match (une requête chacun, 10 par minute) pour compter les penalties ;
    le détail déjà lu est gardé en mémoire (cache), seuls les nouveaux matchs sont lus à chaque lancement."""
    diag, erreurs, tous = [], [], []
    for lg, code in CODES_API.items():
        try:
            try:
                matchs = appel_api(token, f"competitions/{code}/matches?status=FINISHED&season={annee}").get("matches", [])
            except urllib.error.HTTPError as err:
                if err.code != 400:
                    raise
                time.sleep(7)
                matchs = appel_api(token, f"competitions/{code}/matches?status=FINISHED").get("matches", [])
            avec_arb = avec_buts = 0
            types = set()
            for m in matchs:
                refs = [r for r in m.get("referees", []) if r.get("type", "REFEREE") == "REFEREE"] or m.get("referees", [])
                if not refs:
                    continue
                avec_arb += 1
                buts = m.get("goals") or []
                if buts:
                    avec_buts += 1
                    types |= {g.get("type") for g in buts}
                tous.append({"id": str(m["id"]), "lg": lg, "ref": refs[0]["name"],
                             "pen": sum(1 for g in buts if g.get("type") == "PENALTY") if buts and any(g.get("type") for g in buts) else None})
            diag.append(f"{lg} : {len(matchs)} matchs terminés, {avec_arb} avec arbitre, {avec_buts} avec buts détaillés, types de buts vus : {sorted(t for t in types if t)}")
        except Exception as err:
            erreurs.append(f"{lg} : {err}")
        time.sleep(7)  # plan gratuit : 10 requêtes par minute
    for m in tous:
        if m["pen"] is not None:
            cache[m["id"]] = {"lg": m["lg"], "ref": m["ref"], "pen": m["pen"]}
    # détails manquants : arbitres désignés d'abord, puis la Premier League
    manque = [m for m in tous if m["id"] not in cache]
    manque.sort(key=lambda m: (not any(m["ref"].split()[-1].lower() == str(v).split()[-1].lower() for v in desig),
                               m["lg"] != "Premier League"))
    lus = 0
    for m in manque[:LIMITE_API]:
        try:
            d = appel_api(token, f"matches/{m['id']}")
            buts = d.get("goals") or []
            if buts and any(g.get("type") for g in buts):
                cache[m["id"]] = {"lg": m["lg"], "ref": m["ref"], "pen": sum(1 for g in buts if g.get("type") == "PENALTY")}
            elif d.get("score", {}).get("fullTime", {}).get("home") == 0 and d["score"]["fullTime"].get("away") == 0:
                cache[m["id"]] = {"lg": m["lg"], "ref": m["ref"], "pen": 0}  # 0-0 : aucun penalty marqué
            lus += 1
        except Exception as err:
            erreurs.append(f"match {m['id']} : {err}")
            break
        time.sleep(7)
    diag.append(f"détails lus ce lancement : {lus}, matchs en mémoire : {len(cache)} sur {len(tous)}")
    arb = {}
    for v in cache.values():
        a = arb.setdefault(v["lg"], {}).setdefault(v["ref"], {"m": 0, "p": 0})
        a["m"] += 1
        a["p"] += v["pen"]
    return arb, diag, erreurs

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    annee = now.year if now.month >= 7 else now.year - 1
    code = faits.codes_saisons(now.date())[0]
    DIAG_API = []
    try:
        anc = json.load(open("penalties.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    jeton = os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()
    if not jeton:
        DIAG_API = ["API : FOOTBALL_DATA_TOKEN absent (secret GitHub non transmis à l'étape)"]
    if jeton:
        try:
            anc = json.load(open("penalties.json", encoding="utf-8"))
            cache_api = anc.get("cache_api", {}) if anc.get("saison") == annee else {}
        except (OSError, ValueError):
            anc, cache_api = {}, {}
        try:
            desig = list(json.load(open("arbitres.json", encoding="utf-8")).values())
        except (OSError, ValueError):
            desig = []
        arb, diag, erreurs = via_api(jeton, annee, cache_api, desig)
        for e in erreurs:
            print("ERREUR", e)
        for d in diag:
            print(d)
        if arb:
            with open("penalties.json", "w", encoding="utf-8") as f:
                json.dump({"maj": now.isoformat(timespec="minutes"), "saison": annee, "source": "football-data.org",
                           "erreurs": erreurs, "diag": diag, "arbitres": arb, "cache_api": cache_api},
                          f, ensure_ascii=False, separators=(",", ":"))
            print("penalties.json écrit via l'API")
            raise SystemExit(0)
        print("API sans résultat : repli sur Understat")
        DIAG_API = ["API : " + x for x in diag] + ["API erreur : " + x for x in erreurs]
    try:
        ancien = json.load(open("penalties.json", encoding="utf-8"))
        cache = ancien.get("cache", {}) if ancien.get("saison") == annee else {}
    except (OSError, ValueError):
        cache = {}
    try:
        desig = list(json.load(open("arbitres.json", encoding="utf-8")).values())
    except (OSError, ValueError):
        desig = []
    erreurs, nouveaux, diag = [], 0, []
    try:
        jour = {e["lg"] for e in json.load(open("data.json", encoding="utf-8"))["matchs"]}
    except (OSError, ValueError, KeyError):
        jour = set()
    # d'abord les championnats qui ont un match dans la fenêtre du site
    for lg, div in sorted(DIV.items(), key=lambda x: x[0] not in jour):
        try:
            html = joueurs.telecharger(f"{joueurs.BASE}{joueurs.CODES[lg]}/{annee}")
            diag.append(f"{lg} : page Understat {len(html)} caractères, datesData présent : {'datesData' in html}, JSON.parse présent : {'JSON.parse' in html}")
            dates = [d for d in (joueurs.extraire(html, "datesData") or []) if d.get("isResult")]
            refs = arbitres_fd(div, code)
            titres = sorted({d["h"]["title"] for d in dates} | {d["a"]["title"] for d in dates})
            inv = {}
            for fd in {x for p in refs for x in p}:
                t = joueurs.trouver(fd, titres)
                if t:
                    inv[t] = fd
            def arbitre_de(d):
                return refs.get((inv.get(d["h"]["title"]), inv.get(d["a"]["title"])))
            # d'abord les matchs des arbitres désignés (arbitres.json), sans limite : on veut leurs chiffres tout de suite
            dates.sort(key=lambda d: 0 if arbitre_de(d) and any(
                faits_nom(arbitre_de(d)) == faits_nom(v) for v in desig) else 1)
            rattaches = sum(1 for d in dates if arbitre_de(d))
            diag.append(f"{lg} : {len(dates)} matchs Understat, {len(refs)} matchs avec arbitre (CSV), {len(inv)} équipes rapprochées, {rattaches} matchs reliés")
            for d in dates:
                ref = arbitre_de(d)
                prio = bool(ref) and any(faits_nom(ref) == faits_nom(v) for v in desig)
                if d["id"] in cache or (nouveaux >= LIMITE and not prio):
                    continue
                if not ref:
                    continue
                time.sleep(1.5)
                tirs = joueurs.extraire(joueurs.telecharger(f"https://understat.com/match/{d['id']}"), "shotsData") or {}
                n = sum(1 for c in ("h", "a") for t in tirs.get(c, []) if t.get("situation") == "Penalty")
                cache[d["id"]] = {"lg": lg, "ref": ref, "pen": n}
                nouveaux += 1
        except Exception as err:
            erreurs.append(f"{lg} : {err}")
        time.sleep(3)
    arb = {}
    for v in cache.values():
        a = arb.setdefault(v["lg"], {}).setdefault(v["ref"], {"m": 0, "p": 0})
        a["m"] += 1
        a["p"] += v["pen"]
    for e in erreurs:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("penalties.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": annee, "erreurs": erreurs, "cache_api": anc.get("cache_api", {}), "diag": DIAG_API + diag,
                   "arbitres": arb, "cache": cache}, f, ensure_ascii=False, separators=(",", ":"))
    print(nouveaux, "nouveaux matchs analysés,", len(cache), "en mémoire")
