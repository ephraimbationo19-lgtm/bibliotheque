#!/usr/bin/env python3
"""Test de bout en bout rapide, sans serveur externe."""

import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app

app.DB_PATH = str(Path(tempfile.mkdtemp()) / "test.db")  # base isolée

server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{port}"


def get(path):
    with urllib.request.urlopen(base + path) as r:
        return r.status, r.read(), r.headers


def post(path, data):
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(base + path, body) as r:
        return r.status, r.read()


if __name__ == "__main__":
    app.init_db()
    checks = []

    checks.append(("dashboard", get("/")[0] == 200))
    post("/livres", {"titre": "Le Petit Prince", "auteur": "Saint-Exupery",
                     "isbn": "9780156012195", "exemplaires": "3", "annee": "1943",
                     "categorie": "Jeunesse"})
    checks.append(("livre créé", b"Le Petit Prince" in get("/livres")[1]))
    post("/adherents", {"nom": "Dupont", "prenom": "Marie",
                        "email": "marie@exemple.com", "date_adhesion": "2026-01-10"})
    checks.append(("adhérent créé", b"Dupont" in get("/adherents")[1]))
    post("/prets", {"livre_id": "1", "adherent_id": "1",
                    "date_pret": "2026-11-01", "date_retour_prevue": "2026-11-15"})
    page = get("/prets")[1]
    checks.append(("prêt créé", b"En retard" in page))
    post("/prets/1/retour", {})
    page = get("/prets?filtre=rendus")[1]
    checks.append(("retour + pénalité", b"Rendu le" in page and b"FCFA" in page))
    status, data, headers = get("/export/prets")
    checks.append(("export CSV", status == 200 and b"Penalit" in data or b"FCFA" in data))
    status, data, headers = get("/manifest.webmanifest")
    checks.append(("manifest", status == 200 and b"standalone" in data))
    status, data, headers = get("/sw.js")
    checks.append(("service worker", status == 200 and b"caches.open" in data))
    status, data, headers = get("/icon-192.png")
    checks.append(("icône PNG", status == 200 and data.startswith(b"\x89PNG")))
    html = get("/")[1]
    checks.append(("balises PWA", b"manifest.webmanifest" in html and b"/sw.js" in html))

    for nom, ok in checks:
        print(f"{'OK ' if ok else 'ÉCHEC'} {nom}")
    print(f"\n{sum(ok for _, ok in checks)}/{len(checks)} vérifications réussies")
    server.shutdown()
