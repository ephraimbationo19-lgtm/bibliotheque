#!/usr/bin/env python3
"""Gestionnaire de bibliothèque — application web autonome (stdlib uniquement).

Lancement : python3 app.py   puis   http://127.0.0.1:8000
Données   : bibliotheque.db (SQLite, créé automatiquement au premier lancement)
"""

import csv
import html
import io
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = str(BASE_DIR / "bibliotheque.db")
PORT = 8000
TARIF_RETARD_JOUR = 200   # FCFA par jour de retard
JOURS_PRET = 14           # durée par défaut d'un prêt
MAX_PROLONGATIONS = 2


# --------------------------------------------------------------------------
# Base de données
# --------------------------------------------------------------------------
@contextmanager
def database():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with database() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS livres (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            titre        TEXT NOT NULL,
            auteur       TEXT NOT NULL DEFAULT '',
            isbn         TEXT DEFAULT '',
            editeur      TEXT DEFAULT '',
            annee        INTEGER,
            categorie    TEXT DEFAULT '',
            exemplaires  INTEGER NOT NULL DEFAULT 1,
            disponibles  INTEGER NOT NULL DEFAULT 1,
            created_at   TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS adherents (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            nom            TEXT NOT NULL,
            prenom         TEXT NOT NULL DEFAULT '',
            email          TEXT DEFAULT '',
            telephone      TEXT DEFAULT '',
            date_adhesion  TEXT NOT NULL,
            created_at     TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS prets (
            id                INTEGER PRIMARY KEY AUTOINCREMENT,
            livre_id          INTEGER NOT NULL REFERENCES livres(id) ON DELETE CASCADE,
            adherent_id       INTEGER NOT NULL REFERENCES adherents(id) ON DELETE CASCADE,
            date_pret         TEXT NOT NULL,
            date_retour_prevue TEXT NOT NULL,
            date_retour_reelle TEXT,
            prolongations     INTEGER NOT NULL DEFAULT 0,
            penalite          REAL NOT NULL DEFAULT 0,
            created_at        TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_prets_livre ON prets(livre_id);
        CREATE INDEX IF NOT EXISTS idx_prets_adherent ON prets(adherent_id);
        """)


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def e(value):
    """Échappe une valeur pour l'insérer en HTML."""
    return html.escape(str(value if value is not None else ""))


def get(form, key, default=""):
    values = form.get(key)
    return values[0] if values else default


def as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def jours_retard(row):
    """Nombre de jours de retard d'un prêt (0 si rendu à temps)."""
    fin = date.fromisoformat(row["date_retour_reelle"]) if row["date_retour_reelle"] else date.today()
    prevue = date.fromisoformat(row["date_retour_prevue"])
    return max(0, (fin - prevue).days)


def aujourd_hui():
    return date.today().isoformat()


css = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;
 background:#f4f6fb;color:#1e2533;font-size:15px;line-height:1.5}
nav{background:#1f2a44;padding:0 24px;display:flex;align-items:center;gap:6px;
 flex-wrap:wrap;box-shadow:0 2px 8px #0002}
nav .brand{color:#fff;font-weight:700;font-size:18px;margin-right:22px;padding:14px 0}
nav a{color:#c7d0e3;text-decoration:none;padding:14px 12px;font-size:14px;font-weight:500}
nav a:hover{color:#fff}
nav a.active{color:#fff;border-bottom:3px solid #5b8def}
.container{max-width:1180px;margin:0 auto;padding:28px 24px 60px}
.page-head{display:flex;align-items:center;justify-content:space-between;gap:16px;
 margin-bottom:22px;flex-wrap:wrap}
h1{font-size:26px;color:#18203a}
h2{font-size:18px;margin-bottom:14px;color:#18203a}
.btn{background:#3b6fe0;color:#fff;border:0;border-radius:7px;padding:10px 16px;
 font-size:14px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-block}
.btn:hover{background:#2c5cc4}
.btn.secondary{background:#e8edf7;color:#25345c}
.btn.secondary:hover{background:#d9e2f3}
.btn.danger{background:#d64545}
.btn.danger:hover{background:#b93434}
.btn.small{padding:6px 11px;font-size:13px}
.msg{background:#e3f6e9;color:#1d7a3f;border:1px solid #b6e3c4;padding:11px 15px;
 border-radius:7px;margin-bottom:18px;font-weight:500}
.msg.err{background:#fdeaea;color:#a12b2b;border-color:#f3c2c2}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:16px;margin-bottom:28px}
.card{background:#fff;border-radius:10px;padding:18px 20px;box-shadow:0 1px 4px #0001;
 border-top:3px solid #3b6fe0}
.card .label{color:#6b7488;font-size:13px;font-weight:600;text-transform:uppercase;letter-spacing:.4px}
.card .value{font-size:30px;font-weight:700;color:#18203a;margin-top:6px}
.card.warn{border-top-color:#e0a23b}
.card.ok{border-top-color:#2fae6a}
.panel{background:#fff;border-radius:10px;padding:22px;box-shadow:0 1px 4px #0001}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:11px 12px;border-bottom:1px solid #eef0f5;font-size:14px}
th{color:#6b7488;font-size:12px;text-transform:uppercase;letter-spacing:.4px}
tr:last-child td{border-bottom:0}
tbody tr:hover{background:#f8faff}
.badge{display:inline-block;padding:3px 9px;border-radius:20px;font-size:12px;font-weight:600}
.badge.ok{background:#e3f6e9;color:#1d7a3f}
.badge.warn{background:#fff1d9;color:#a86a13}
.badge.late{background:#fdeaea;color:#b02e2e}
.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:16px}
input,select,textarea{width:100%;padding:10px 12px;border:1px solid #d4dae6;border-radius:7px;
 font:inherit;background:#fff;color:#1e2533}
input:focus,select:focus,textarea:focus{outline:2px solid #9fbcff;border-color:#3b6fe0}
label{display:block;font-weight:600;font-size:13px;color:#4a5369;margin-bottom:6px}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:18px;max-width:720px}
.field.full{grid-column:1/-1}
.form-actions{grid-column:1/-1;display:flex;gap:10px;margin-top:6px}
.search{width:320px;max-width:100%}
.actions{display:flex;gap:6px;flex-wrap:wrap}
.empty{text-align:center;color:#8a92a5;padding:36px 10px}
a.link{color:#3b6fe0;text-decoration:none;font-weight:600}
a.link:hover{text-decoration:underline}
.export-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
.export-item{border:1px solid #e3e8f2;border-radius:8px;padding:18px}
.export-item h3{margin-bottom:6px;font-size:16px}
.export-item p{color:#6b7488;font-size:13px;margin-bottom:12px}
@media(max-width:640px){.form-grid{grid-template-columns:1fr}nav{padding:0 12px}
 nav .brand{width:100%;margin-right:0}.container{padding:20px 14px}}
"""


def page(titre, contenu, active="", message="", erreur=False):
    liens = [
        ("", "Tableau de bord", "/"),
        ("livres", "Livres", "/livres"),
        ("adherents", "Adhérents", "/adherents"),
        ("prets", "Prêts / Retours", "/prets"),
        ("export", "Export", "/export"),
    ]
    nav = "".join(
        f'<a href="{url}" class="{"active" if active == key else ""}">{e(label)}</a>'
        for key, label, url in liens
    )
    msg = f'<div class="msg{" err" if erreur else ""}">{e(message)}</div>' if message else ""
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#1f2a44">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon-192.png">
<link rel="apple-touch-icon" href="/icon-192.png">
<title>{e(titre)} — Bibliothèque</title><style>{css}</style></head><body>
<nav><span class="brand">📚 Bibliothèque</span>{nav}</nav>
<div class="container">{msg}{contenu}</div>
<script>
if ('serviceWorker' in navigator) {{
  window.addEventListener('load', function () {{
    navigator.serviceWorker.register('/sw.js').catch(function () {{}});
  }});
}}
</script></body></html>"""


def redirect(location, message="", erreur=False):
    """Redirection 303 avec message éventuel passé en query string."""
    if message:
        from urllib.parse import urlencode
        sep = "&" if "?" in location else "?"
        location += sep + urlencode({"msg": message, "err": "1" if erreur else "0"})
    return None, 303, location


def reponse_html(body, status=200):
    return body.encode("utf-8"), status, "text/html; charset=utf-8"


def fichier_static(nom):
    """Les fichiers PWA sont lus depuis le dossier de l'application."""
    try:
        return (BASE_DIR / nom).read_bytes()
    except OSError:
        return b""


# --------------------------------------------------------------------------
# Vues
# --------------------------------------------------------------------------
def vue_dashboard(qs):
    with database() as c:
        titres = c.execute("SELECT COUNT(*) FROM livres").fetchone()[0]
        exemplaires = c.execute("SELECT COALESCE(SUM(exemplaires),0) FROM livres").fetchone()[0]
        dispos = c.execute("SELECT COALESCE(SUM(disponibles),0) FROM livres").fetchone()[0]
        adherents = c.execute("SELECT COUNT(*) FROM adherents").fetchone()[0]
        en_cours = c.execute(
            "SELECT COUNT(*) FROM prets WHERE date_retour_reelle IS NULL").fetchone()[0]
        retards = c.execute(
            "SELECT COUNT(*) FROM prets WHERE date_retour_prevue < ? AND date_retour_reelle IS NULL",
            (aujourd_hui(),)).fetchone()[0]
        recents = c.execute("""
            SELECT p.*, l.titre, a.nom, a.prenom FROM prets p
            JOIN livres l ON l.id=p.livre_id JOIN adherents a ON a.id=p.adherent_id
            ORDER BY p.id DESC LIMIT 6""").fetchall()

    carts = [
        ("Titres", titres, ""),
        ("Exemplaires", exemplaires, ""),
        ("Disponibles", dispos, "ok"),
        ("Adhérents", adherents, ""),
        ("Prêts en cours", en_cours, ""),
        ("En retard", retards, "warn" if retards else "ok"),
    ]
    cartes = "".join(
        f'<div class="card {cls}"><div class="label">{e(label)}</div>'
        f'<div class="value">{e(val)}</div></div>' for label, val, cls in carts
    )
    lignes = ""
    for p in recents:
        retard = jours_retard(p)
        if p["date_retour_reelle"]:
            etat = '<span class="badge ok">Rendu</span>'
        elif retard:
            etat = f'<span class="badge late">Retard {retard} j</span>'
        else:
            etat = '<span class="badge warn">En cours</span>'
        lignes += (f'<tr><td>{e(p["titre"])}</td>'
                   f'<td>{e(p["nom"])} {e(p["prenom"])}</td>'
                   f'<td>{e(p["date_pret"])}</td><td>{etat}</td></tr>')
    tableau = (f'<table><thead><tr><th>Livre</th><th>Adhérent</th><th>Prêté le</th>'
               f'<th>État</th></tr></thead><tbody>{lignes or ""}</tbody></table>')
    if not lignes:
        tableau = '<div class="empty">Aucun prêt enregistré pour le moment.</div>'
    contenu = (f'<div class="page-head"><h1>Tableau de bord</h1>'
               f'<a class="btn" href="/prets/nouveau">+ Nouveau prêt</a></div>'
               f'<div class="cards">{cartes}</div>'
               f'<div class="panel"><h2>Activité récente</h2>{tableau}</div>')
    msg = qs.get("msg", [""])[0]
    return reponse_html(page("Tableau de bord", contenu, "", msg,
                             qs.get("err", ["0"])[0] == "1"))


def vue_livres(qs):
    q = qs.get("q", [""])[0].strip()
    with database() as c:
        if q:
            like = f"%{q}%"
            rows = c.execute("""SELECT * FROM livres WHERE titre LIKE ? OR auteur LIKE ?
                                OR isbn LIKE ? OR categorie LIKE ? ORDER BY titre""",
                             (like, like, like, like)).fetchall()
        else:
            rows = c.execute("SELECT * FROM livres ORDER BY titre").fetchall()
    lignes = ""
    for r in rows:
        if r["disponibles"] > 0:
            dispo = f'<span class="badge ok">{r["disponibles"]}/{r["exemplaires"]} dispo</span>'
        else:
            dispo = '<span class="badge late">Épuisé</span>'
        lignes += (f'<tr><td><strong>{e(r["titre"])}</strong><br><small>{e(r["auteur"])}</small></td>'
                   f'<td>{e(r["isbn"])}</td><td>{e(r["categorie"])}</td>'
                   f'<td>{e(r["annee"])}</td><td>{dispo}</td>'
                   f'<td><div class="actions">'
                   f'<a class="btn small secondary" href="/livres/{r["id"]}/modifier">Modifier</a>'
                   f'<form method="post" action="/livres/{r["id"]}/supprimer" '
                   f'onsubmit="return confirm(\'Supprimer ce livre ?\')">'
                   f'<button class="btn small danger" type="submit">Supprimer</button></form>'
                   f'</div></td></tr>')
    tableau = (f'<table><thead><tr><th>Titre / Auteur</th><th>ISBN</th><th>Catégorie</th>'
               f'<th>Année</th><th>Disponibilité</th><th>Actions</th></tr></thead>'
               f'<tbody>{lignes}</tbody></table>') if lignes else \
              '<div class="empty">Aucun livre trouvé.</div>'
    contenu = (f'<div class="page-head"><h1>Livres</h1>'
               f'<a class="btn" href="/livres/nouveau">+ Nouveau livre</a></div>'
               f'<div class="toolbar"><form method="get" action="/livres">'
               f'<input class="search" name="q" placeholder="Rechercher titre, auteur, ISBN…" '
               f'value="{e(q)}"></form></div>'
               f'<div class="panel">{tableau}</div>')
    msg = qs.get("msg", [""])[0]
    return reponse_html(page("Livres", contenu, "livres", msg,
                             qs.get("err", ["0"])[0] == "1"))


def vue_form_livre(qs, livre=None):
    titre_page = "Modifier le livre" if livre else "Nouveau livre"
    v = livre or {}
    def val(k, d=""):
        return e(v[k]) if livre and v[k] is not None else d
    action = f'/livres/{livre["id"]}/modifier' if livre else "/livres"
    form = f"""<div class="page-head"><h1>{e(titre_page)}</h1>
<a class="link" href="/livres">← Retour aux livres</a></div>
<div class="panel"><form method="post" action="{action}"><div class="form-grid">
<div class="field full"><label>Titre *</label><input name="titre" required value="{val('titre')}"></div>
<div class="field"><label>Auteur</label><input name="auteur" value="{val('auteur')}"></div>
<div class="field"><label>ISBN</label><input name="isbn" value="{val('isbn')}"></div>
<div class="field"><label>Éditeur</label><input name="editeur" value="{val('editeur')}"></div>
<div class="field"><label>Année</label><input name="annee" type="number" value="{val('annee')}"></div>
<div class="field"><label>Catégorie</label><input name="categorie" value="{val('categorie')}"></div>
<div class="field"><label>Nombre d'exemplaires *</label>
<input name="exemplaires" type="number" min="1" required value="{val('exemplaires', '1')}"></div>
<div class="form-actions"><button class="btn" type="submit">Enregistrer</button>
<a class="btn secondary" href="/livres">Annuler</a></div>
</div></form></div>"""
    return reponse_html(page(titre_page, form, "livres"))


def vue_adherents(qs):
    q = qs.get("q", [""])[0].strip()
    with database() as c:
        if q:
            like = f"%{q}%"
            rows = c.execute("""SELECT * FROM adherents WHERE nom LIKE ? OR prenom LIKE ?
                                OR email LIKE ? OR telephone LIKE ? ORDER BY nom""",
                             (like, like, like, like)).fetchall()
        else:
            rows = c.execute("SELECT * FROM adherents ORDER BY nom").fetchall()
    lignes = ""
    for r in rows:
        lignes += (f'<tr><td><strong>{e(r["nom"])} {e(r["prenom"])}</strong></td>'
                   f'<td>{e(r["email"])}</td><td>{e(r["telephone"])}</td>'
                   f'<td>{e(r["date_adhesion"])}</td>'
                   f'<td><div class="actions">'
                   f'<a class="btn small secondary" href="/adherents/{r["id"]}/modifier">Modifier</a>'
                   f'<form method="post" action="/adherents/{r["id"]}/supprimer" '
                   f'onsubmit="return confirm(\'Supprimer cet adhérent et son historique ?\')">'
                   f'<button class="btn small danger" type="submit">Supprimer</button></form>'
                   f'</div></td></tr>')
    tableau = (f'<table><thead><tr><th>Nom</th><th>Email</th><th>Téléphone</th>'
               f'<th>Adhésion</th><th>Actions</th></tr></thead><tbody>{lignes}</tbody></table>') \
        if lignes else '<div class="empty">Aucun adhérent trouvé.</div>'
    contenu = (f'<div class="page-head"><h1>Adhérents</h1>'
               f'<a class="btn" href="/adherents/nouveau">+ Nouvel adhérent</a></div>'
               f'<div class="toolbar"><form method="get" action="/adherents">'
               f'<input class="search" name="q" placeholder="Rechercher un adhérent…" value="{e(q)}">'
               f'</form></div><div class="panel">{tableau}</div>')
    msg = qs.get("msg", [""])[0]
    return reponse_html(page("Adhérents", contenu, "adherents", msg,
                             qs.get("err", ["0"])[0] == "1"))


def vue_form_adherent(adherent=None):
    titre_page = "Modifier l'adhérent" if adherent else "Nouvel adhérent"
    v = adherent or {}
    def val(k, d=""):
        return e(v[k]) if adherent and v[k] is not None else d
    action = f'/adherents/{adherent["id"]}/modifier' if adherent else "/adherents"
    form = f"""<div class="page-head"><h1>{e(titre_page)}</h1>
<a class="link" href="/adherents">← Retour aux adhérents</a></div>
<div class="panel"><form method="post" action="{action}"><div class="form-grid">
<div class="field"><label>Nom *</label><input name="nom" required value="{val('nom')}"></div>
<div class="field"><label>Prénom</label><input name="prenom" value="{val('prenom')}"></div>
<div class="field"><label>Email</label><input name="email" type="email" value="{val('email')}"></div>
<div class="field"><label>Téléphone</label><input name="telephone" value="{val('telephone')}"></div>
<div class="field"><label>Date d'adhésion *</label>
<input name="date_adhesion" type="date" required value="{val('date_adhesion', aujourd_hui())}"></div>
<div class="form-actions"><button class="btn" type="submit">Enregistrer</button>
<a class="btn secondary" href="/adherents">Annuler</a></div>
</div></form></div>"""
    return reponse_html(page(titre_page, form, "adherents"))


def vue_prets(qs):
    filtre = qs.get("filtre", ["tous"])[0]
    with database() as c:
        where = ""
        if filtre == "cours":
            where = "WHERE p.date_retour_reelle IS NULL"
        elif filtre == "retards":
            where = ("WHERE p.date_retour_prevue < ? AND p.date_retour_reelle IS NULL")
        elif filtre == "rendus":
            where = "WHERE p.date_retour_reelle IS NOT NULL"
        if "%" in where:
            rows = c.execute(f"""SELECT p.*, l.titre, a.nom, a.prenom FROM prets p
                JOIN livres l ON l.id=p.livre_id JOIN adherents a ON a.id=p.adherent_id
                {where} ORDER BY p.date_retour_prevue""", (aujourd_hui(),)).fetchall()
        else:
            rows = c.execute(f"""SELECT p.*, l.titre, a.nom, a.prenom FROM prets p
                JOIN livres l ON l.id=p.livre_id JOIN adherents a ON a.id=p.adherent_id
                {where} ORDER BY p.id DESC""").fetchall()
    def onglet(key, label):
        return (f'<a class="btn small {"secondary" if filtre != key else ""}" '
                f'href="/prets?filtre={key}">{e(label)}</a>')
    onglets = "".join([onglet("tous", "Tous"), onglet("cours", "En cours"),
                       onglet("retards", "En retard"), onglet("rendus", "Rendus")])
    lignes = ""
    for p in rows:
        retard = jours_retard(p)
        if p["date_retour_reelle"]:
            etat = '<span class="badge ok">Rendu le ' + e(p["date_retour_reelle"]) + '</span>'
            action = ""
            if p["penalite"]:
                action = f'<small>{e(p["penalite"])} FCFA</small>'
        elif retard:
            etat = f'<span class="badge late">Retard {retard} j</span>'
            action = (f'<form method="post" action="/prets/{p["id"]}/retour">'
                      f'<button class="btn small" type="submit">Enregistrer retour</button></form>')
        else:
            etat = '<span class="badge warn">En cours</span>'
            action = (f'<div class="actions">'
                      f'<form method="post" action="/prets/{p["id"]}/prolonger">'
                      f'<button class="btn small secondary" type="submit">+7 jours '
                      f'({p["prolongations"]}/{MAX_PROLONGATIONS})</button></form>'
                      f'<form method="post" action="/prets/{p["id"]}/retour">'
                      f'<button class="btn small" type="submit">Retour</button></form></div>')
        lignes += (f'<tr><td><strong>{e(p["titre"])}</strong></td>'
                   f'<td>{e(p["nom"])} {e(p["prenom"])}</td>'
                   f'<td>{e(p["date_pret"])}</td><td>{e(p["date_retour_prevue"])}</td>'
                   f'<td>{etat}</td><td>{action}</td></tr>')
    tableau = (f'<table><thead><tr><th>Livre</th><th>Adhérent</th><th>Prêté le</th>'
               f'<th>Return prévu</th><th>État</th><th>Actions</th></tr></thead>'
               f'<tbody>{lignes}</tbody></table>') if lignes else \
              '<div class="empty">Aucun prêt dans cette catégorie.</div>'
    contenu = (f'<div class="page-head"><h1>Prêts & retours</h1>'
               f'<a class="btn" href="/prets/nouveau">+ Nouveau prêt</a></div>'
               f'<div class="toolbar">{onglets}</div><div class="panel">{tableau}</div>')
    msg = qs.get("msg", [""])[0]
    return reponse_html(page("Prêts", contenu, "prets", msg,
                             qs.get("err", ["0"])[0] == "1"))


def vue_form_pret(qs):
    with database() as c:
        livres = c.execute("""SELECT id, titre, exemplaires, disponibles FROM livres
                              WHERE disponibles > 0 ORDER BY titre""").fetchall()
        adherents = c.execute("SELECT id, nom, prenom FROM adherents ORDER BY nom").fetchall()
    def opts_livres():
        return "".join(f'<option value="{l["id"]}">{e(l["titre"])} '
                       f'({l["disponibles"]}/{l["exemplaires"]} dispo)</option>' for l in livres)
    def opts_adherents():
        return "".join(f'<option value="{a["id"]}">{e(a["nom"])} {e(a["prenom"])}</option>'
                       for a in adherents)
    prevue = (date.today() + timedelta(days=JOURS_PRET)).isoformat()
    form = f"""<div class="page-head"><h1>Nouveau prêt</h1>
<a class="link" href="/prets">← Retour aux prêts</a></div>
<div class="panel"><form method="post" action="/prets"><div class="form-grid">
<div class="field"><label>Livre *</label><select name="livre_id" required>
{opts_livres()}</select></div>
<div class="field"><label>Adhérent *</label><select name="adherent_id" required>
{opts_adherents()}</select></div>
<div class="field"><label>Date du prêt *</label>
<input name="date_pret" type="date" required value="{aujourd_hui()}"></div>
<div class="field"><label>Date de retour prévue *</label>
<input name="date_retour_prevue" type="date" required value="{prevu}"></div>
<div class="form-actions"><button class="btn" type="submit">Enregistrer le prêt</button>
<a class="btn secondary" href="/prets">Annuler</a></div>
</div></form></div>"""
    if not livres:
        form = ('<div class="msg err">Aucun livre disponible. Ajoutez des exemplaires '
                'avant de créer un prêt.</div>' + form)
    if not adherents:
        form = ('<div class="msg err">Aucun adhérent enregistré. Ajoutez un adhérent '
                'avant de créer un prêt.</div>' + form)
    return reponse_html(page("Nouveau prêt", form, "prets"))


def vue_export(qs):
    msg = qs.get("msg", [""])[0]
    items = [
        ("Livres", "Tous les livres avec exemplaires et disponibilités", "/export/livres"),
        ("Adhérents", "Tous les adhérents et leurs coordonnées", "/export/adherents"),
        ("Prêts", "Historique complet des prêts et pénalités", "/export/prets"),
    ]
    cartes = "".join(
        f'<div class="export-item"><h3>{e(t)}</h3><p>{e(d)}</p>'
        f'<a class="btn small" href="{url}">Télécharger CSV</a></div>'
        for t, d, url in items
    )
    contenu = (f'<div class="page-head"><h1>Export des données</h1></div>'
               f'<div class="export-list">{cartes}</div>')
    return reponse_html(page("Export", contenu, "export", msg,
                             qs.get("err", ["0"])[0] == "1"))


def csv_response(nom, entete, lignes):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(entete)
    writer.writerows(lignes)
    data = ("\ufeff" + buf.getvalue()).encode("utf-8")  # BOM pour Excel
    return data, 200, "text/csv; charset=utf-8", f'attachment; filename="{nom}.csv"'


# --------------------------------------------------------------------------
# Actions POST
# --------------------------------------------------------------------------
def action_livre_creation(form):
    titre = get(form, "titre").strip()
    if not titre:
        return redirect("/livres/nouveau", "Le titre est obligatoire.", True)
    ex = max(1, as_int(get(form, "exemplaires", "1"), 1))
    with database() as c:
        c.execute("""INSERT INTO livres
            (titre,auteur,isbn,editeur,annee,categorie,exemplaires,disponibles)
            VALUES (?,?,?,?,?,?,?,?)""",
            (titre, get(form, "auteur"), get(form, "isbn"), get(form, "editeur"),
             as_int(get(form, "annee"), 0) or None, get(form, "categorie"), ex, ex))
    return redirect("/livres", "Livre ajouté.")


def action_livre_modification(livre_id, form):
    titre = get(form, "titre").strip()
    if not titre:
        return redirect(f"/livres/{livre_id}/modifier", "Le titre est obligatoire.", True)
    ex = max(1, as_int(get(form, "exemplaires", "1"), 1))
    with database() as c:
        en_cours = c.execute("""SELECT COUNT(*) FROM prets WHERE livre_id=?
                                AND date_retour_reelle IS NULL""", (livre_id,)).fetchone()[0]
        dispo = max(0, ex - en_cours)
        c.execute("""UPDATE livres SET titre=?,auteur=?,isbn=?,editeur=?,annee=?,
                     categorie=?,exemplaires=?,disponibles=? WHERE id=?""",
                  (titre, get(form, "auteur"), get(form, "isbn"), get(form, "editeur"),
                   as_int(get(form, "annee"), 0) or None, get(form, "categorie"),
                   ex, dispo, livre_id))
    return redirect("/livres", "Livre mis à jour.")


def action_livre_suppression(livre_id):
    with database() as c:
        en_cours = c.execute("""SELECT COUNT(*) FROM prets WHERE livre_id=?
                                AND date_retour_reelle IS NULL""", (livre_id,)).fetchone()[0]
        if en_cours:
            return redirect("/livres", "Impossible : des exemplaires sont encore prêtés.", True)
        c.execute("DELETE FROM livres WHERE id=?", (livre_id,))
    return redirect("/livres", "Livre supprimé.")


def action_adherent_creation(form):
    nom = get(form, "nom").strip()
    if not nom:
        return redirect("/adherents/nouveau", "Le nom est obligatoire.", True)
    date_adh = get(form, "date_adhesion") or aujourd_hui()
    with database() as c:
        c.execute("""INSERT INTO adherents (nom,prenom,email,telephone,date_adhesion)
                     VALUES (?,?,?,?,?)""",
                  (nom, get(form, "prenom"), get(form, "email"), get(form, "telephone"), date_adh))
    return redirect("/adherents", "Adhérent ajouté.")


def action_adherent_modification(adherent_id, form):
    nom = get(form, "nom").strip()
    if not nom:
        return redirect(f"/adherents/{adherent_id}/modifier", "Le nom est obligatoire.", True)
    with database() as c:
        c.execute("""UPDATE adherents SET nom=?,prenom=?,email=?,telephone=?,date_adhesion=?
                     WHERE id=?""",
                  (nom, get(form, "prenom"), get(form, "email"), get(form, "telephone"),
                   get(form, "date_adhesion") or aujourd_hui(), adherent_id))
    return redirect("/adherents", "Adhérent mis à jour.")


def action_adherent_suppression(adherent_id):
    with database() as c:
        c.execute("DELETE FROM adherents WHERE id=?", (adherent_id,))
    return redirect("/adherents", "Adhérent supprimé.")


def action_pret_creation(form):
    livre_id = as_int(get(form, "livre_id"))
    adherent_id = as_int(get(form, "adherent_id"))
    date_pret = get(form, "date_pret") or aujourd_hui()
    prevue = get(form, "date_retour_prevue") or \
        (date.fromisoformat(date_pret) + timedelta(days=JOURS_PRET)).isoformat()
    with database() as c:
        livre = c.execute("SELECT disponibles FROM livres WHERE id=?", (livre_id,)).fetchone()
        adherent = c.execute("SELECT id FROM adherents WHERE id=?", (adherent_id,)).fetchone()
        if not livre or not adherent:
            return redirect("/prets/nouveau", "Livre ou adhérent invalide.", True)
        if livre["disponibles"] <= 0:
            return redirect("/prets/nouveau", "Ce livre n'est plus disponible.", True)
        c.execute("""INSERT INTO prets (livre_id,adherent_id,date_pret,date_retour_prevue)
                     VALUES (?,?,?,?)""", (livre_id, adherent_id, date_pret, prevue))
        c.execute("UPDATE livres SET disponibles=disponibles-1 WHERE id=?", (livre_id,))
    return redirect("/prets", "Prêt enregistré.")


def action_pret_retour(pret_id):
    with database() as c:
        p = c.execute("SELECT * FROM prets WHERE id=? AND date_retour_reelle IS NULL",
                      (pret_id,)).fetchone()
        if not p:
            return redirect("/prets", "Ce prêt est déjà rendu ou introuvable.", True)
        retard = jours_retard(p)
        penalite = retard * TARIF_RETARD_JOUR
        c.execute("""UPDATE prets SET date_retour_reelle=?, penalite=? WHERE id=?""",
                  (aujourd_hui(), penalite, pret_id))
        c.execute("UPDATE livres SET disponibles=disponibles+1 WHERE id=?", (p["livre_id"],))
    msg = "Retour enregistré." + (f" Pénalité de {penalite} FCFA ({retard} j de retard)." if retard else "")
    return redirect("/prets", msg)


def action_pret_prolongation(pret_id):
    with database() as c:
        p = c.execute("SELECT * FROM prets WHERE id=? AND date_retour_reelle IS NULL",
                      (pret_id,)).fetchone()
        if not p:
            return redirect("/prets", "Prêt introuvable.", True)
        if p["prolongations"] >= MAX_PROLONGATIONS:
            return redirect("/prets", "Nombre maximum de prolongations atteint.", True)
        nouvelle = (date.fromisoformat(p["date_retour_prevue"]) + timedelta(days=7)).isoformat()
        c.execute("""UPDATE prets SET date_retour_prevue=?, prolongations=prolongations+1
                     WHERE id=?""", (nouvelle, pret_id))
    return redirect("/prets", "Prêt prolongé de 7 jours.")


def action_export(kind):
    with database() as c:
        if kind == "livres":
            rows = c.execute("SELECT * FROM livres ORDER BY titre").fetchall()
            return csv_response("livres",
                ["ID", "Titre", "Auteur", "ISBN", "Éditeur", "Année", "Catégorie",
                 "Exemplaires", "Disponibles"],
                [[r["id"], r["titre"], r["auteur"], r["isbn"], r["editeur"],
                  r["annee"], r["categorie"], r["exemplaires"], r["disponibles"]]
                 for r in rows])
        if kind == "adherents":
            rows = c.execute("SELECT * FROM adherents ORDER BY nom").fetchall()
            return csv_response("adherents",
                ["ID", "Nom", "Prénom", "Email", "Téléphone", "Date d'adhésion"],
                [[r["id"], r["nom"], r["prenom"], r["email"], r["telephone"],
                  r["date_adhesion"]] for r in rows])
        rows = c.execute("""SELECT p.*, l.titre, a.nom, a.prenom FROM prets p
            JOIN livres l ON l.id=p.livre_id JOIN adherents a ON a.id=p.adherent_id
            ORDER BY p.id DESC""").fetchall()
        return csv_response("prets",
            ["ID", "Livre", "Adhérent", "Date prêt", "Retour prévu", "Retour réel",
             "Prolongations", "Pénalité (FCFA)", "Retard (j)"],
            [[r["id"], r["titre"], f'{r["nom"]} {r["prenom"]}', r["date_pret"],
              r["date_retour_prevue"], r["date_retour_reelle"], r["prolongations"],
              r["penalite"], jours_retard(r)] for r in rows])


# --------------------------------------------------------------------------
# Serveur HTTP
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # console silencieuse

    def _send(self, data, status=200, content_type="text/html; charset=utf-8", extra=None):
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if extra:
            self.send_header("Content-Disposition", extra)
        self.end_headers()
        self.wfile.write(data)

    def _form(self):
        length = int(self.headers.get("Content-Length", 0))
        if not length:
            return {}
        return parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)

    def do_GET(self):
        u = urlsplit(self.path)
        path, qs = u.path, parse_qs(u.query, keep_blank_values=True)
        try:
            if path == "/":
                out = vue_dashboard(qs)
            elif path == "/livres":
                out = vue_livres(qs)
            elif path == "/livres/nouveau":
                out = vue_form_livre(qs)
            elif m := re.fullmatch(r"/livres/(\d+)/modifier", path):
                with database() as c:
                    livre = c.execute("SELECT * FROM livres WHERE id=?", (int(m[1]),)).fetchone()
                out = vue_form_livre(qs, livre) if livre else self._redirect404("/livres")
            elif path == "/adherents":
                out = vue_adherents(qs)
            elif path == "/adherents/nouveau":
                out = vue_form_adherent()
            elif m := re.fullmatch(r"/adherents/(\d+)/modifier", path):
                with database() as c:
                    ad = c.execute("SELECT * FROM adherents WHERE id=?", (int(m[1]),)).fetchone()
                out = vue_form_adherent(ad) if ad else self._redirect404("/adherents")
            elif path == "/prets":
                out = vue_prets(qs)
            elif path == "/prets/nouveau":
                out = vue_form_pret(qs)
            elif path == "/export":
                out = vue_export(qs)
            elif m := re.fullmatch(r"/export/(livres|adherents|prets)", path):
                out = action_export(m[1])
            elif path in ("/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"):
                types = {"/manifest.webmanifest": "application/manifest+json",
                         "/sw.js": "application/javascript",
                         "/icon-192.png": "image/png",
                         "/icon-512.png": "image/png"}
                out = (fichier_static(path.lstrip("/")), 200, types[path])
            elif path == "/favicon.ico":
                self._send(b"", 204)
                return
            else:
                self._send(page("Introuvable", '<div class="panel"><h1>404</h1>'
                                '<p>Cette page n\'existe pas.</p></div>'), 404)
                return
            self._send(*out[:3], extra=out[3] if len(out) > 3 else None)
        except Exception as exc:
            self._send(page("Erreur", f'<div class="panel"><h1>Erreur</h1><p>{e(exc)}</p></div>'), 500)

    def do_POST(self):
        path = urlsplit(self.path).path
        form = self._form()
        try:
            if path == "/livres":
                out = action_livre_creation(form)
            elif m := re.fullmatch(r"/livres/(\d+)/modifier", path):
                out = action_livre_modification(int(m[1]), form)
            elif m := re.fullmatch(r"/livres/(\d+)/supprimer", path):
                out = action_livre_suppression(int(m[1]))
            elif path == "/adherents":
                out = action_adherent_creation(form)
            elif m := re.fullmatch(r"/adherents/(\d+)/modifier", path):
                out = action_adherent_modification(int(m[1]), form)
            elif m := re.fullmatch(r"/adherents/(\d+)/supprimer", path):
                out = action_adherent_suppression(int(m[1]))
            elif path == "/prets":
                out = action_pret_creation(form)
            elif m := re.fullmatch(r"/prets/(\d+)/retour", path):
                out = action_pret_retour(int(m[1]))
            elif m := re.fullmatch(r"/prets/(\d+)/prolonger", path):
                out = action_pret_prolongation(int(m[1]))
            else:
                self._send(page("Introuvable", "<h1>404</h1>"), 404)
                return
            if out[1] == 303:
                self.send_response(303)
                self.send_header("Location", out[2])
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._send(*out[:3])
        except Exception as exc:
            self._send(page("Erreur", f'<div class="panel"><h1>Erreur</h1><p>{e(exc)}</p></div>'), 500)

    def _redirect404(self, location):
        return (b"", 303, location)


if __name__ == "__main__":
    init_db()
    print(f"Bibliothèque prête : http://127.0.0.1:{PORT}")
    print("Appuyez sur Ctrl+C pour arrêter.")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nArrêté.")
