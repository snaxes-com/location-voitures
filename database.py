import sqlite3
from pathlib import Path
from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).parent / "location.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = get_connection()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            mot_de_passe TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('client', 'admin')),
            telephone TEXT,
            niveau_permission TEXT
        );

        CREATE TABLE IF NOT EXISTS voitures (
            id_voiture INTEGER PRIMARY KEY AUTOINCREMENT,
            marque TEXT NOT NULL,
            modele TEXT NOT NULL,
            immatriculation TEXT NOT NULL UNIQUE,
            prix_journalier REAL NOT NULL CHECK(prix_journalier > 0),
            statut TEXT NOT NULL DEFAULT 'disponible' CHECK(statut IN ('disponible', 'maintenance')),
            image_filename TEXT
        );

        CREATE TABLE IF NOT EXISTS reservations (
            id_reservation INTEGER PRIMARY KEY AUTOINCREMENT,
            id_client INTEGER NOT NULL,
            id_voiture INTEGER NOT NULL,
            id_admin INTEGER,
            date_debut TEXT NOT NULL,
            date_fin TEXT NOT NULL,
            montant REAL NOT NULL CHECK(montant >= 0),
            statut TEXT NOT NULL DEFAULT 'en attente' CHECK(statut IN ('en attente', 'acceptee', 'refusee')),
            FOREIGN KEY (id_client) REFERENCES utilisateurs(id),
            FOREIGN KEY (id_voiture) REFERENCES voitures(id_voiture),
            FOREIGN KEY (id_admin) REFERENCES utilisateurs(id)
        );
        """
    )

    cols = [c["name"] for c in cur.execute("PRAGMA table_info(voitures)").fetchall()]
    if "image_filename" not in cols:
        cur.execute("ALTER TABLE voitures ADD COLUMN image_filename TEXT")

    users_seed = [
        (
            "Admin Agence",
            "admin@agence.ma",
            generate_password_hash("Admin123!"),
            "admin",
            None,
            "FULL",
        ),
        (
            "Youssef El Amrani",
            "client@agence.ma",
            generate_password_hash("Client123!"),
            "client",
            "+212 6 61 23 45 67",
            None,
        ),
    ]
    for u in users_seed:
        cur.execute(
            """
            INSERT OR IGNORE INTO utilisateurs (nom, email, mot_de_passe, role, telephone, niveau_permission)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            u,
        )

    cars_seed = [
        ("Dacia", "Logan", "12345-A-26", 280.0, "disponible", None),
        ("Renault", "Clio 5", "67890-B-26", 350.0, "disponible", None),
        ("Hyundai", "Tucson", "54321-D-26", 650.0, "disponible", None),
        ("Peugeot", "208", "98765-A-26", 320.0, "maintenance", None),
    ]
    for c in cars_seed:
        cur.execute(
            """
            INSERT OR IGNORE INTO voitures (marque, modele, immatriculation, prix_journalier, statut, image_filename)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            c,
        )

    conn.commit()
    conn.close()