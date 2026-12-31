"""Penalties sifflés par arbitre -> penalties.json
- arbitre de chaque match : API gratuite football-data.org (clé dans FOOTBALL_DATA_TOKEN), sinon CSV football-data.co.uk
- penalties de chaque match : tirs de la page du match sur Understat (situation « Penalty », marqués ET ratés)
Les résultats sont gardés en mémoire dans penalties.json : chaque lancement n'analyse que les nouveaux matchs."""
import csv, io, json, os, time, urllib.error, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
import faits, joueurs

LIGUES = {"Premier League": ("PL", "EPL", "E0"), "La Liga": ("PD", "La_liga", "SP1"),
          "Bundesliga": ("BL1", "Bundesliga", "D1"), "Serie A": ("SA", "Serie_A", "I1"), "Ligue 1": ("FL1", "Ligue_1", "F1")}
LIMITE = 250  # matchs Understat analysés par lancement

def appel_api(token, chemin):
    req = urllib.request.Request("https://api.football-data.org/v4/" + chemin, headers={"X-Auth-Token": token})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))

def arbitres_api(token, code, annee):
    """[(nom domicile, nom extérieur, arbitre)] pour les matchs terminés d'un championnat."""
    try:
        matchs = appel_api(token, f"competitions/{code}/matches?status=FINISHED&season={annee}").get("matches", [])
    except urllib.error.HTTPError as err:
        if err.code != 400:
            raise
        time.sleep(7)
        matchs = appel_api(token, f"competitions/{code}/matches?status=FINISHED").get("matches", [])
    out = []
    for m in matchs:
        refs = [r for r in m.get("referees", []) if r.get("type", "REFEREE") == "REFEREE"] or m.get("referees", [])
        if refs:
            h, a = m["homeTeam"], m["awayTeam"]
            out.append(([h.get("shortName"), h.get("name"), h.get("tla")], [a.get("shortName"), a.get("name"), a.get("tla")],
                        refs[0]["name"]))
    return out, len(matchs)

def arbitres_csv(div, code):
    rows = csv.DictReader(io.StringIO(faits.telecharger(f"{faits.BASE}mmz4281/{code}/{div}.csv")))
    return [([r["HomeTeam"]], [r["AwayTeam"]], r["Referee"].strip()) for r in rows
            if r.get("HomeTeam") and (r.get("Referee") or "").strip()], 0

def titre_understat(noms, titres):
    for n in noms:
        if n:
            t = joueurs.trouver(n, titres)
            if t:
                return t

def meme_nom(a, b):
    return str(a).split()[-1].lower() == str(b).split()[-1].lower()

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    annee = now.year if now.month >= 7 else now.year - 1
    code_csv = faits.codes_saisons(now.date())[0]
    jeton = os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()
    try:
        anc = json.load(open("penalties.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    cache = anc.get("cache", {}) if anc.get("saison") == annee else {}
    try:
        desig = list(json.load(open("arbitres.json", encoding="utf-8")).values())
    except (OSError, ValueError):
        desig = []
    try:
        jour = {e["lg"] for e in json.load(open("data.json", encoding="utf-8"))["matchs"]}
    except (OSError, ValueError, KeyError):
        jour = set()
    diag = ["source des arbitres : " + ("API football-data.org" if jeton else "CSV football-data.co.uk (clé absente)")]
    erreurs, nouveaux = [], 0
    for lg, (api, ust, div) in sorted(LIGUES.items(), key=lambda x: x[0] not in jour):
        try:
            refs, total = arbitres_api(jeton, api, annee) if jeton else arbitres_csv(div, code_csv)
            if jeton:
                time.sleep(7)  # plan gratuit : 10 requêtes par minute
            teams, players, dates = joueurs.donnees_ligue(ust, annee)
            res = [d for d in dates if d.get("isResult")]
            titres = sorted({d["h"]["title"] for d in res} | {d["a"]["title"] for d in res})
            par_paire = {}
            for hn, an, ref in refs:
                th, ta = titre_understat(hn, titres), titre_understat(an, titres)
                if th and ta:
                    par_paire[(th, ta)] = ref
            lies = [(d, par_paire[(d["h"]["title"], d["a"]["title"])]) for d in res
                    if (d["h"]["title"], d["a"]["title"]) in par_paire]
            diag.append(f"{lg} : {len(refs)} matchs avec arbitre, {len(res)} matchs Understat, {len(lies)} reliés")
            lies.sort(key=lambda x: not any(meme_nom(x[1], v) for v in desig))  # arbitres désignés d'abord
            for d, ref in lies:
                prio = any(meme_nom(ref, v) for v in desig)
                if d["id"] in cache or (nouveaux >= LIMITE and not prio):
                    continue
                time.sleep(1.5)
                tirs = joueurs.tirs_du_match(d["id"])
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
    diag.append(f"{nouveaux} nouveaux matchs analysés, {len(cache)} en mémoire")
    for e in erreurs:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("penalties.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": annee, "source": "football-data.org + Understat",
                   "erreurs": erreurs, "diag": diag, "arbitres": arb, "cache": cache}, f, ensure_ascii=False, separators=(",", ":"))
