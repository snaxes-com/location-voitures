import re
import sqlite3
import uuid
from datetime import date
from functools import wraps
from pathlib import Path
from urllib.request import Request, urlopen
from ddgs import DDGS
from flask import Flask, flash, redirect, render_template, request, session, url_for
from database import get_connection, init_db
from models import Administrateur, Client, Reservation, Utilisateur, Voiture
import os


app = Flask(__name__)
app.secret_key = "cle-secrete-ensiassd-tp2-location"

UPLOAD_FOLDER = Path(__file__).parent / "static" / "uploads"
UPLOAD_FOLDER.mkdir(parents=True, exist_ok=True)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

init_db()


def telecharger_photo_google(marque: str, modele: str) -> str | None:
    requete = f"{marque} {modele} car"
    try:
        with DDGS() as ddgs:
            resultats = list(ddgs.images(requete, max_results=6))

        for item in resultats:
            url_img = item.get("image")
            if not url_img:
                continue
            try:
                req = Request(url_img, headers={"User-Agent": "Mozilla/5.0"})
                with urlopen(req, timeout=6) as resp:
                    data = resp.read()
                    if len(data) < 2000:
                        continue
                    content_type = (resp.headers.get("Content-Type") or "").lower()
                    if "png" in content_type or url_img.lower().endswith(".png"):
                        ext = ".png"
                    elif "webp" in content_type or url_img.lower().endswith(".webp"):
                        ext = ".webp"
                    else:
                        ext = ".jpg"

                    nom_final = f"{uuid.uuid4().hex}{ext}"
                    (UPLOAD_FOLDER / nom_final).write_bytes(data)
                    return nom_final
            except Exception:
                continue
    except Exception:
        return None

    return None


def charger_utilisateur_depuis_row(row) -> Utilisateur:
    if row["role"] == "admin":
        return Administrateur(
            user_id=row["id"],
            nom=row["nom"],
            email=row["email"],
            mot_de_passe_hash=row["mot_de_passe"],
            niveau_permission=row["niveau_permission"] or "FULL",
        )
    return Client(
        user_id=row["id"],
        nom=row["nom"],
        email=row["email"],
        mot_de_passe_hash=row["mot_de_passe"],
        telephone=row["telephone"] or "",
    )


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Veuillez vous connecter ou créer un compte pour effectuer cette action.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Authentification requise.", "warning")
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            flash("Accès refusé : fonctionnalité réservée aux administrateurs.", "danger")
            return redirect(url_for("catalogue"))
        return f(*args, **kwargs)

    return decorated


@app.route("/", methods=["GET"])
def index():
    if "user_id" in session and session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    return redirect(url_for("catalogue"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        email = request.form.get("email", "").strip().lower()
        telephone = request.form.get("telephone", "").strip()
        mot_de_passe = request.form.get("mot_de_passe", "")
        confirmation = request.form.get("confirmation", "")

        if not nom or not email or not telephone or not mot_de_passe:
            flash("Tous les champs sont obligatoires.", "danger")
            return render_template("register.html")

        # US01 : validation stricte du format email côté serveur
        if not EMAIL_REGEX.match(email):
            flash("Format d'adresse email invalide.", "danger")
            return render_template("register.html")

        if len(mot_de_passe) < 6:
            flash("Le mot de passe doit contenir au moins 6 caractères.", "danger")
            return render_template("register.html")

        if mot_de_passe != confirmation:
            flash("La confirmation du mot de passe ne correspond pas.", "danger")
            return render_template("register.html")

        mot_de_passe_hash = Utilisateur.hash_mot_de_passe(mot_de_passe)

        conn = get_connection()
        try:
            conn.execute(
                """
                INSERT INTO utilisateurs (nom, email, mot_de_passe, role, telephone, niveau_permission)
                VALUES (?, ?, ?, 'client', ?, NULL)
                """,
                (nom, email, mot_de_passe_hash, telephone),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            flash("Un compte existe déjà avec cette adresse email.", "danger")
            return render_template("register.html")

        conn.close()
        flash("Compte client créé avec succès ! Vous pouvez maintenant vous connecter.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        mot_de_passe = request.form.get("mot_de_passe", "")

        conn = get_connection()
        row = conn.execute("SELECT * FROM utilisateurs WHERE email = ?", (email,)).fetchone()
        conn.close()

        if row:
            utilisateur = charger_utilisateur_depuis_row(row)
            if utilisateur.se_connecter(mot_de_passe):
                session["user_id"] = utilisateur.id
                session["nom"] = utilisateur.nom
                session["role"] = utilisateur.role
                flash(f"Bienvenue, {utilisateur.nom} !", "success")
                return redirect(utilisateur.get_espace_url())

        flash("Email ou mot de passe incorrect. Accès refusé.", "danger")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("Vous êtes déconnecté. Vous naviguez en mode visiteur.", "info")
    return redirect(url_for("catalogue"))


@app.route("/catalogue")
def catalogue():
    marque = request.args.get("marque", "").strip()
    modele = request.args.get("modele", "").strip()
    prix_min_str = request.args.get("prix_min", "").strip()
    prix_max_str = request.args.get("prix_max", "").strip()

    query = "SELECT * FROM voitures WHERE statut = 'disponible'"
    params = []

    if marque:
        query += " AND LOWER(marque) LIKE ?"
        params.append(f"%{marque.lower()}%")
    if modele:
        query += " AND LOWER(modele) LIKE ?"
        params.append(f"%{modele.lower()}%")

    # US06 : filtre prix minimum
    if prix_min_str:
        try:
            prix_min = float(prix_min_str)
            query += " AND prix_journalier >= ?"
            params.append(prix_min)
        except ValueError:
            flash("Prix minimum invalide.", "warning")

    if prix_max_str:
        try:
            prix_max = float(prix_max_str)
            query += " AND prix_journalier <= ?"
            params.append(prix_max)
        except ValueError:
            flash("Prix maximum invalide.", "warning")

    query += " ORDER BY prix_journalier ASC"

    conn = get_connection()
    rows = conn.execute(query, params).fetchall()
    conn.close()

    voitures = [
        Voiture(
            id_voiture=r["id_voiture"],
            marque=r["marque"],
            modele=r["modele"],
            immatriculation=r["immatriculation"],
            prix_journalier=r["prix_journalier"],
            statut=r["statut"],
            image_filename=r["image_filename"],
        )
        for r in rows
    ]

    return render_template(
        "catalogue.html",
        voitures=voitures,
        filtres={
            "marque": marque,
            "modele": modele,
            "prix_min": prix_min_str,
            "prix_max": prix_max_str,
        },
    )


# US05 : détails d'une voiture + US07 : vérification indépendante de disponibilité
@app.route("/voitures/<int:id_voiture>", methods=["GET", "POST"])
def details_voiture(id_voiture: int):
    conn = get_connection()
    car_row = conn.execute("SELECT * FROM voitures WHERE id_voiture = ?", (id_voiture,)).fetchone()
    if not car_row:
        conn.close()
        flash("Voiture introuvable.", "danger")
        return redirect(url_for("catalogue"))

    existing_rows = conn.execute(
        """
        SELECT date_debut, date_fin, statut
        FROM reservations
        WHERE id_voiture = ? AND statut IN ('en attente', 'acceptee')
        ORDER BY date_debut ASC
        """,
        (id_voiture,),
    ).fetchall()
    conn.close()

    voiture = Voiture(
        id_voiture=car_row["id_voiture"],
        marque=car_row["marque"],
        modele=car_row["modele"],
        immatriculation=car_row["immatriculation"],
        prix_journalier=car_row["prix_journalier"],
        statut=car_row["statut"],
        image_filename=car_row["image_filename"],
    )

    resultat_dispo = None
    verif_dates = {"date_debut": "", "date_fin": ""}

    if request.method == "POST":
        d_deb_str = request.form.get("check_debut", "").strip()
        d_fin_str = request.form.get("check_fin", "").strip()
        verif_dates = {"date_debut": d_deb_str, "date_fin": d_fin_str}

        try:
            d_deb = date.fromisoformat(d_deb_str)
            d_fin = date.fromisoformat(d_fin_str)
            if d_fin <= d_deb:
                resultat_dispo = {
                    "disponible": False,
                    "message": "La date de fin doit être postérieure à la date de début.",
                }
            else:
                dispo = voiture.verifier_disponibilite(d_deb, d_fin, [dict(r) for r in existing_rows])
                nb_jours = (d_fin - d_deb).days
                montant_estime = round(nb_jours * voiture.prix_journalier, 2)
                if dispo:
                    resultat_dispo = {
                        "disponible": True,
                        "message": f"Disponible du {d_deb} au {d_fin} ({nb_jours} j) — Montant estimé : {montant_estime:.2f} MAD.",
                    }
                else:
                    resultat_dispo = {
                        "disponible": False,
                        "message": f"Indisponible du {d_deb} au {d_fin} (chevauchement avec une réservation existante ou véhicule en maintenance).",
                    }
        except ValueError:
            resultat_dispo = {
                "disponible": False,
                "message": "Veuillez saisir des dates valides.",
            }

    return render_template(
        "details_voiture.html",
        voiture=voiture,
        reservations_actives=existing_rows,
        resultat_dispo=resultat_dispo,
        verif_dates=verif_dates,
    )


@app.route("/reserver", methods=["POST"])
@login_required
def reserver():
    id_voiture = request.form.get("id_voiture", type=int)
    date_debut_str = request.form.get("date_debut", "").strip()
    date_fin_str = request.form.get("date_fin", "").strip()

    try:
        date_debut = date.fromisoformat(date_debut_str)
        date_fin = date.fromisoformat(date_fin_str)
    except ValueError:
        flash("Veuillez saisir des dates valides (AAAA-MM-JJ).", "danger")
        return redirect(url_for("catalogue"))

    if date_fin <= date_debut:
        flash("La date de fin doit être postérieure à la date de début.", "danger")
        return redirect(url_for("catalogue"))

    conn = get_connection()
    car_row = conn.execute("SELECT * FROM voitures WHERE id_voiture = ?", (id_voiture,)).fetchone()
    if not car_row:
        conn.close()
        flash("Voiture introuvable.", "danger")
        return redirect(url_for("catalogue"))

    voiture = Voiture(
        id_voiture=car_row["id_voiture"],
        marque=car_row["marque"],
        modele=car_row["modele"],
        immatriculation=car_row["immatriculation"],
        prix_journalier=car_row["prix_journalier"],
        statut=car_row["statut"],
        image_filename=car_row["image_filename"],
    )

    existing_rows = conn.execute(
        "SELECT date_debut, date_fin, statut FROM reservations WHERE id_voiture = ?",
        (id_voiture,),
    ).fetchall()
    reservations_existantes = [dict(r) for r in existing_rows]

    if not voiture.verifier_disponibilite(date_debut, date_fin, reservations_existantes):
        conn.close()
        flash(
            f"La voiture {voiture.marque} {voiture.modele} n'est pas disponible sur cette période.",
            "danger",
        )
        return redirect(url_for("catalogue"))

    reservation = Reservation(
        id_reservation=None,
        id_client=session["user_id"],
        id_voiture=voiture.id_voiture,
        date_debut=date_debut,
        date_fin=date_fin,
        statut="en attente",
    )
    montant = reservation.calculer_montant(voiture.prix_journalier)

    conn.execute(
        """
        INSERT INTO reservations (id_client, id_voiture, date_debut, date_fin, montant, statut)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            reservation.id_client,
            reservation.id_voiture,
            reservation.date_debut.isoformat(),
            reservation.date_fin.isoformat(),
            montant,
            reservation.statut,
        ),
    )
    conn.commit()
    conn.close()

    flash(
        f"Demande enregistrée (statut : en attente). Montant estimé : {montant:.2f} MAD.",
        "success",
    )
    return redirect(url_for("mes_reservations"))


@app.route("/mes-reservations")
@login_required
def mes_reservations():
    conn = get_connection()
    rows = conn.execute(
        """
        SELECT r.*, v.marque, v.modele, v.immatriculation
        FROM reservations r
        JOIN voitures v ON r.id_voiture = v.id_voiture
        WHERE r.id_client = ?
        ORDER BY r.id_reservation DESC
        """,
        (session["user_id"],),
    ).fetchall()
    conn.close()
    return render_template("mes_reservations.html", reservations=rows)


@app.route("/admin")
@admin_required
def admin_dashboard():
    aujourd_hui = date.today().isoformat()
    conn = get_connection()
    voitures = conn.execute("SELECT * FROM voitures ORDER BY id_voiture DESC").fetchall()
    demandes = conn.execute(
        """
        SELECT r.*, u.nom AS client_nom, u.email AS client_email,
               v.marque, v.modele, v.immatriculation
        FROM reservations r
        JOIN utilisateurs u ON r.id_client = u.id
        JOIN voitures v ON r.id_voiture = v.id_voiture
        ORDER BY r.id_reservation DESC
        """
    ).fetchall()

    # US16 : locations acceptées distinguées en cours / passées
    locations_en_cours = conn.execute(
        """
        SELECT r.*, u.nom AS client_nom, u.email AS client_email,
               v.marque, v.modele, v.immatriculation
        FROM reservations r
        JOIN utilisateurs u ON r.id_client = u.id
        JOIN voitures v ON r.id_voiture = v.id_voiture
        WHERE r.statut = 'acceptee' AND r.date_fin >= ?
        ORDER BY r.date_debut ASC
        """,
        (aujourd_hui,),
    ).fetchall()

    locations_passees = conn.execute(
        """
        SELECT r.*, u.nom AS client_nom, u.email AS client_email,
               v.marque, v.modele, v.immatriculation
        FROM reservations r
        JOIN utilisateurs u ON r.id_client = u.id
        JOIN voitures v ON r.id_voiture = v.id_voiture
        WHERE r.statut = 'acceptee' AND r.date_fin < ?
        ORDER BY r.date_fin DESC
        """,
        (aujourd_hui,),
    ).fetchall()
    conn.close()

    return render_template(
        "admin_dashboard.html",
        voitures=voitures,
        demandes=demandes,
        locations_en_cours=locations_en_cours,
        locations_passees=locations_passees,
    )


@app.route("/admin/voitures/ajouter", methods=["POST"])
@admin_required
def ajouter_voiture():
    marque = request.form.get("marque", "").strip()
    modele = request.form.get("modele", "").strip()
    immatriculation = request.form.get("immatriculation", "").strip().upper()
    prix_str = request.form.get("prix_journalier", "").strip()
    statut = request.form.get("statut", "disponible").strip()

    if not marque or not modele or not immatriculation or not prix_str:
        flash("Tous les champs (marque, modèle, immatriculation, prix journalier) sont obligatoires.", "danger")
        return redirect(url_for("admin_dashboard"))

    try:
        prix_journalier = float(prix_str)
        if prix_journalier <= 0:
            raise ValueError()
    except ValueError:
        flash("Le prix journalier doit être un nombre positif.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn = get_connection()
    existe = conn.execute(
        "SELECT id_voiture FROM voitures WHERE immatriculation = ?", (immatriculation,)
    ).fetchone()
    if existe:
        conn.close()
        flash(f"L'immatriculation '{immatriculation}' existe déjà dans le parc.", "danger")
        return redirect(url_for("admin_dashboard"))

    image_filename = telecharger_photo_google(marque, modele)

    try:
        conn.execute(
            """
            INSERT INTO voitures (marque, modele, immatriculation, prix_journalier, statut, image_filename)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (marque, modele, immatriculation, prix_journalier, statut, image_filename),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        if image_filename:
            chemin_img = UPLOAD_FOLDER / image_filename
            if chemin_img.exists():
                chemin_img.unlink()
        conn.close()
        flash(f"L'immatriculation '{immatriculation}' existe déjà dans le parc.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn.close()

    if image_filename:
        flash(f"Voiture {marque} {modele} ({immatriculation}) ajoutée avec sa photo !", "success")
    else:
        flash(f"Voiture {marque} {modele} ({immatriculation}) ajoutée (aucune photo trouvée).", "warning")

    return redirect(url_for("admin_dashboard"))


# US11 : modifier une voiture
@app.route("/admin/voitures/<int:id_voiture>/modifier", methods=["GET", "POST"])
@admin_required
def modifier_voiture(id_voiture: int):
    conn = get_connection()
    voiture = conn.execute("SELECT * FROM voitures WHERE id_voiture = ?", (id_voiture,)).fetchone()
    if not voiture:
        conn.close()
        flash("Voiture introuvable.", "danger")
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        marque = request.form.get("marque", "").strip()
        modele = request.form.get("modele", "").strip()
        immatriculation = request.form.get("immatriculation", "").strip().upper()
        prix_str = request.form.get("prix_journalier", "").strip()
        statut = request.form.get("statut", "disponible").strip()

        if not marque or not modele or not immatriculation or not prix_str:
            conn.close()
            flash("Tous les champs obligatoires doivent être renseignés.", "danger")
            return redirect(url_for("modifier_voiture", id_voiture=id_voiture))

        try:
            prix_journalier = float(prix_str)
            if prix_journalier <= 0:
                raise ValueError()
        except ValueError:
            conn.close()
            flash("Le prix journalier doit être un nombre positif.", "danger")
            return redirect(url_for("modifier_voiture", id_voiture=id_voiture))

        try:
            conn.execute(
                """
                UPDATE voitures
                SET marque = ?, modele = ?, immatriculation = ?, prix_journalier = ?, statut = ?
                WHERE id_voiture = ?
                """,
                (marque, modele, immatriculation, prix_journalier, statut, id_voiture),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            flash(f"L'immatriculation '{immatriculation}' est déjà utilisée par un autre véhicule.", "danger")
            return redirect(url_for("modifier_voiture", id_voiture=id_voiture))

        conn.close()
        flash(f"Voiture #{id_voiture} mise à jour avec succès.", "success")
        return redirect(url_for("admin_dashboard"))

    conn.close()
    return render_template("modifier_voiture.html", voiture=voiture)


@app.route("/admin/voitures/<int:id_voiture>/supprimer", methods=["POST"])
@admin_required
def supprimer_voiture(id_voiture: int):
    conn = get_connection()
    voiture = conn.execute("SELECT * FROM voitures WHERE id_voiture = ?", (id_voiture,)).fetchone()
    if not voiture:
        conn.close()
        flash("Voiture introuvable.", "danger")
        return redirect(url_for("admin_dashboard"))

    resa_liee = conn.execute(
        "SELECT id_reservation FROM reservations WHERE id_voiture = ? LIMIT 1",
        (id_voiture,),
    ).fetchone()
    if resa_liee:
        conn.close()
        flash("Impossible de supprimer cette voiture : des réservations y sont rattachées.", "warning")
        return redirect(url_for("admin_dashboard"))

    image_filename = voiture["image_filename"]
    conn.execute("DELETE FROM voitures WHERE id_voiture = ?", (id_voiture,))
    conn.commit()
    conn.close()

    if image_filename:
        chemin_image = UPLOAD_FOLDER / image_filename
        if chemin_image.exists():
            chemin_image.unlink()

    flash(f"Voiture {voiture['marque']} {voiture['modele']} supprimée.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/reservations/<int:id_reservation>/decision", methods=["POST"])
@admin_required
def traiter_reservation(id_reservation: int):
    action = request.form.get("action")
    nouveau_statut = "acceptee" if action == "accepter" else "refusee" if action == "refuser" else None

    if not nouveau_statut:
        flash("Action invalide.", "danger")
        return redirect(url_for("admin_dashboard"))

    conn = get_connection()
    resa = conn.execute(
        "SELECT * FROM reservations WHERE id_reservation = ?", (id_reservation,)
    ).fetchone()

    if not resa:
        conn.close()
        flash("Réservation introuvable.", "danger")
        return redirect(url_for("admin_dashboard"))

    if resa["statut"] != "en attente":
        conn.close()
        flash("Cette demande a déjà été traitée et ne peut plus être modifiée.", "warning")
        return redirect(url_for("admin_dashboard"))

    if nouveau_statut == "acceptee":
        conflit = conn.execute(
            """
            SELECT id_reservation FROM reservations
            WHERE id_voiture = ?
              AND id_reservation != ?
              AND statut = 'acceptee'
              AND NOT (date_fin < ? OR date_debut > ?)
            """,
            (resa["id_voiture"], id_reservation, resa["date_debut"], resa["date_fin"]),
        ).fetchone()
        if conflit:
            conn.close()
            flash("Impossible d'accepter : une autre réservation acceptée chevauche cette période.", "danger")
            return redirect(url_for("admin_dashboard"))

    conn.execute(
        """
        UPDATE reservations
        SET statut = ?, id_admin = ?
        WHERE id_reservation = ?
        """,
        (nouveau_statut, session["user_id"], id_reservation),
    )
    conn.commit()
    conn.close()

    flash(f"Réservation #{id_reservation} marquée comme '{nouveau_statut}'.", "success")
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    app.run(debug=True)

app.secret_key = os.environ.get("SECRET_KEY", "cle-secrete-ensiassd-tp2-location")
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)