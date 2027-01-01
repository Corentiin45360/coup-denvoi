"""Penalties sifflés par arbitre -> penalties.json
- arbitre de chaque match : API gratuite football-data.org (clé FOOTBALL_DATA_TOKEN), sinon CSV football-data.co.uk
- penalties de chaque match : API gratuite BigBallsData (clé BIGBALLS_KEY), événements « Goal / Penalty »
Mémoire dans penalties.json : chaque lancement n'analyse que les nouveaux jours / matchs."""
import csv, io, json, os, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
import faits, joueurs

LIGUES = {"Premier League": ("PL", "epl", "E0"), "La Liga": ("PD", "laliga", "SP1"),
          "Bundesliga": ("BL1", "bundesliga", "D1"), "Serie A": ("SA", "seriea", "I1"), "Ligue 1": ("FL1", "ligue1", "F1")}
BB = "https://api.bigballsdata.com"
BUDGET = 700      # requêtes BigBallsData max par lancement (plan gratuit : 1000 / jour)
VIDE_APRES = 45   # jours sans aucun match avant de considérer le championnat comme non couvert

def appel_api(token, chemin):
    req = urllib.request.Request("https://api.football-data.org/v4/" + chemin, headers={"X-Auth-Token": token})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))

def arbitres_api(token, code, annee):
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

class BigBalls:
    def __init__(self, cle):
        self.cle, self.n = cle, 0
    def get(self, chemin, params):
        url = BB + chemin + "?" + urllib.parse.urlencode(params)
        for essai in range(3):
            self.n += 1
            time.sleep(0.8)  # limite du plan gratuit : 100 requêtes par minute
            req = urllib.request.Request(url, headers={
                "Authorization": "Bearer " + self.cle, "Accept": "application/json", "User-Agent": "coup-denvoi-robot"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    x = json.loads(r.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as err:
                if err.code == 429 and essai < 2:
                    time.sleep(65)  # trop de requêtes : on attend une minute puis on réessaie
                    continue
                raise
        if isinstance(x, dict):
            for k in ("data", "matches", "events", "results", "items"):
                if isinstance(x.get(k), list):
                    return x[k]
        return x if isinstance(x, list) else []

def penalties_match(evs):
    """Penalties d'un match (marqués / éventuellement ratés si l'API les donne), sans doublons équipe+minute."""
    vus = set()
    for e in evs:
        t = (str(e.get("event_type", "")) + " " + str(e.get("event_detail", ""))).lower()
        if "pen" in t and "shootout" not in t:
            vus.add((e.get("team"), e.get("elapsed"), "miss" in t))
    return len({(a, b) for a, b, _ in vus})

def meme_nom(a, b):
    return str(a).split()[-1].lower() == str(b).split()[-1].lower()

def trouve(noms, titres):
    for n in noms:
        if n:
            t = joueurs.trouver(n, titres)
            if t:
                return t

if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Europe/Paris"))
    annee = now.year if now.month >= 7 else now.year - 1
    debut_saison = date(annee, 7, 25)
    code_csv = faits.codes_saisons(now.date())[0]
    jeton = os.environ.get("FOOTBALL_DATA_TOKEN", "").strip()
    cle = os.environ.get("BIGBALLS_KEY", "").strip()
    try:
        anc = json.load(open("penalties.json", encoding="utf-8"))
    except (OSError, ValueError):
        anc = {}
    ok = anc.get("saison") == annee and anc.get("source", "").startswith("BigBalls")
    cache = anc.get("cache", {}) if ok else {}
    jours = anc.get("jours", {}) if ok else {}   # lg -> {"debut": iso, "fin": iso, "vide": bool}
    diag = ["arbitres : " + ("API football-data.org" if jeton else "CSV football-data.co.uk (clé absente)"),
            "penalties : " + ("BigBallsData" if cle else "CLÉ BIGBALLS_KEY ABSENTE")]
    erreurs, refs_par_lg = [], {}
    bb = BigBalls(cle) if cle else None
    for lg, (api, bbl, div) in LIGUES.items():
        try:
            refs, total = arbitres_api(jeton, api, annee) if jeton else arbitres_csv(div, code_csv)
            refs_par_lg[lg] = refs
            diag.append(f"{lg} : {len(refs)} matchs avec arbitre")
            if jeton:
                time.sleep(7)
        except Exception as err:
            erreurs.append(f"{lg} arbitres : {err}")
    if bb:
        aujourdhui = now.date()
        for lg, (api, bbl, div) in LIGUES.items():
            st = jours.setdefault(lg, {})
            if st.get("vide"):
                diag.append(f"{lg} : ignoré (aucun match trouvé par BigBallsData sur {VIDE_APRES} jours)")
                continue
            try:
                fin = date.fromisoformat(st["fin"]) if st.get("fin") else None
                deb = date.fromisoformat(st["debut"]) if st.get("debut") else None
                # 1) nouveaux jours (depuis le dernier passage), 2) on remonte vers le début de saison
                a_faire = []
                if fin:
                    a_faire += [fin + timedelta(days=i) for i in range(1, (aujourdhui - fin).days + 1)]
                    cur = deb - timedelta(days=1)
                else:
                    cur = aujourdhui
                while cur >= debut_saison and len(a_faire) < 200:
                    a_faire.append(cur)
                    cur -= timedelta(days=1)
                vus_lg = sum(1 for v in cache.values() if v["lg"] == lg)
                for j in a_faire:
                    if bb.n >= BUDGET:
                        break
                    ms = bb.get("/v1/matches", {"sport": "football", "league": bbl, "date": j.isoformat()})
                    complet = True
                    for m in ms:
                        if str(m.get("status", "")).lower() != "finished" or m.get("id") in cache:
                            continue
                        if bb.n >= BUDGET:
                            complet = False
                            break
                        evs = bb.get(f"/v1/matches/{m['id']}/events", {"sport": "football"})
                        cache[m["id"]] = {"lg": lg, "d": j.isoformat(), "h": m["home"]["name"], "a": m["away"]["name"],
                                          "pen": penalties_match(evs)}
                        vus_lg += 1
                    if not complet:
                        break
                    iso = j.isoformat()
                    if j < aujourdhui:   # aujourd'hui : matchs pas forcément terminés, on le refait au prochain lancement
                        st["fin"] = max(st.get("fin", iso), iso)
                    st["debut"] = min(st.get("debut", iso), iso)
                if not st.get("fin"):
                    st["fin"] = st.get("debut")
                jours_scannes = (aujourdhui - date.fromisoformat(st["debut"])).days if st.get("debut") else 0
                if vus_lg == 0 and jours_scannes >= VIDE_APRES:
                    st["vide"] = True
                diag.append(f"{lg} : {vus_lg} matchs avec événements en mémoire, jours couverts depuis {st.get('debut')}")
            except urllib.error.HTTPError as err:
                erreurs.append(f"{lg} BigBalls : HTTP {err.code}")
                if err.code in (401, 403, 429):
                    break
            except Exception as err:
                erreurs.append(f"{lg} BigBalls : {err}")
        diag.append(f"{bb.n} requêtes BigBallsData")
    # agrégation : arbitre (football-data) relié au match BigBalls par les noms d'équipes
    arb = {}
    for lg, refs in refs_par_lg.items():
        mem = [v for v in cache.values() if v["lg"] == lg]
        titres_h = sorted({v["h"] for v in mem} | {v["a"] for v in mem})
        par_paire = {}
        for hn, an, ref in refs:
            th, ta = trouve(hn, titres_h), trouve(an, titres_h)
            if th and ta:
                par_paire[(th, ta)] = ref
        lies = 0
        for v in mem:
            ref = par_paire.get((v["h"], v["a"]))
            if ref:
                a = arb.setdefault(lg, {}).setdefault(ref, {"m": 0, "p": 0})
                a["m"] += 1
                a["p"] += v["pen"]
                lies += 1
        diag.append(f"{lg} : {lies}/{len(mem)} matchs reliés à un arbitre")
    for e in erreurs:
        print("ERREUR", e)
    for d in diag:
        print(d)
    with open("penalties.json", "w", encoding="utf-8") as f:
        json.dump({"maj": now.isoformat(timespec="minutes"), "saison": annee, "source": "BigBallsData + football-data.org",
                   "erreurs": erreurs, "diag": diag, "arbitres": arb, "jours": jours, "cache": cache},
                  f, ensure_ascii=False, separators=(",", ":"))
