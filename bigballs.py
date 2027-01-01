"""Test de l'API BigBallsData (plan gratuit) : penalties + arbitre.
Ecrit bigballs_test.json : ce que l'API renvoie vraiment (echantillons + comptes).
Cle lue dans la variable d'environnement BIGBALLS_KEY (secret GitHub)."""
import json, os, sys, urllib.request, urllib.parse, urllib.error, datetime

BASE = "https://api.bigballsdata.com"
CLE = os.environ.get("BIGBALLS_KEY", "").strip()
LIGUES = {"Premier League": "epl", "La Liga": "laliga", "Serie A": "seriea",
          "Bundesliga": "bundesliga", "Ligue 1": "ligue1"}
JOURS = 10          # derniers jours explores
MAX_EVENTS = 12     # matchs dont on lit les evenements (par ligue, test)
out = {"maj": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M"), "erreurs": [],
       "echantillon_match": None, "echantillon_evenements": None,
       "champs_match": [], "champs_evenement": [], "champs_arbitre": [],
       "ligues": {}}


def appel(chemin, params):
    url = BASE + chemin + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + CLE, "Accept": "application/json",
        "User-Agent": "coup-denvoi-robot"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        corps = ""
        try:
            corps = e.read().decode("utf-8")[:200]
        except Exception:
            pass
        raise RuntimeError("HTTP %s %s %s" % (e.code, chemin, corps))


def liste(x):
    """Sort une liste d'objets d'une reponse, quelle que soit l'enveloppe."""
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        for k in ("data", "matches", "events", "results", "items", "response"):
            if isinstance(x.get(k), list):
                return x[k]
    return []


def cherche_arbitre(o, chemin=""):
    """Cherche recursivement une cle qui contient 'referee' ou 'arbitre'."""
    trouve = []
    if isinstance(o, dict):
        for k, v in o.items():
            c = chemin + "." + k if chemin else k
            if any(m in k.lower() for m in ("referee", "arbitre", "official")):
                trouve.append((c, v))
            trouve += cherche_arbitre(v, c)
    elif isinstance(o, list):
        for v in o[:3]:
            trouve += cherche_arbitre(v, chemin + "[]")
    return trouve


def est_penalty(e):
    t = (str(e.get("event_type", "")) + " " + str(e.get("event_detail", ""))).lower()
    return "pen" in t


def main():
    if not CLE:
        out["erreurs"].append("BIGBALLS_KEY absente : secret GitHub non configure ou non transmis")
        return
    aujourdhui = datetime.date.today()
    for lg, code in LIGUES.items():
        bilan = {"matchs_vus": 0, "termines": 0, "evenements_lus": 0,
                 "penalties": 0, "types": {}, "arbitre_present": 0}
        out["ligues"][lg] = bilan
        termines = []
        for i in range(JOURS):
            jour = (aujourdhui - datetime.timedelta(days=i)).isoformat()
            try:
                rep = appel("/v1/matches", {"sport": "football", "league": code, "date": jour})
            except Exception as e:
                out["erreurs"].append("%s %s : %s" % (lg, jour, e))
                if "401" in str(e) or "403" in str(e):
                    return
                continue
            for m in liste(rep):
                bilan["matchs_vus"] += 1
                if out["echantillon_match"] is None:
                    out["echantillon_match"] = m
                    out["champs_match"] = sorted(m.keys()) if isinstance(m, dict) else []
                if str(m.get("status", "")).lower() == "finished":
                    termines.append(m)
                if cherche_arbitre(m):
                    bilan["arbitre_present"] += 1
                    if not out["champs_arbitre"]:
                        out["champs_arbitre"] = [c for c, _ in cherche_arbitre(m)]
        bilan["termines"] = len(termines)
        for m in termines[:MAX_EVENTS]:
            try:
                rep = appel("/v1/matches/%s/events" % m.get("id"), {"sport": "football"})
            except Exception as e:
                out["erreurs"].append("%s events %s : %s" % (lg, m.get("id"), e))
                continue
            evs = [e for e in liste(rep) if isinstance(e, dict)]
            if evs and out["echantillon_evenements"] is None:
                out["echantillon_evenements"] = evs[:6]
                out["champs_evenement"] = sorted(evs[0].keys())
            bilan["evenements_lus"] += 1
            for e in evs:
                cle = "%s / %s" % (e.get("event_type"), e.get("event_detail"))
                bilan["types"][cle] = bilan["types"].get(cle, 0) + 1
                if est_penalty(e):
                    bilan["penalties"] += 1
            if not bilan["arbitre_present"] and cherche_arbitre(rep):
                bilan["arbitre_present"] += 1
                out["champs_arbitre"] = [c for c, _ in cherche_arbitre(rep)]


try:
    main()
except Exception as e:
    out["erreurs"].append("Erreur inattendue : %s" % e)
with open("bigballs_test.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in ("erreurs", "champs_arbitre", "ligues")}, ensure_ascii=False, indent=1))
