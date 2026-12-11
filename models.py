from abc import ABC, abstractmethod
from datetime import date
from werkzeug.security import check_password_hash, generate_password_hash


class Utilisateur(ABC):
    def __init__(self, user_id: int, nom: str, email: str, mot_de_passe_hash: str, role: str):
        self._id = user_id
        self._nom = nom
        self._email = email
        self._mot_de_passe = mot_de_passe_hash
        self._role = role

    @property
    def id(self) -> int:
        return self._id

    @property
    def nom(self) -> str:
        return self._nom

    @property
    def email(self) -> str:
        return self._email

    @property
    def role(self) -> str:
        return self._role

    @staticmethod
    def hash_mot_de_passe(mot_de_passe_clair: str) -> str:
        return generate_password_hash(mot_de_passe_clair)

    def se_connecter(self, mot_de_passe_clair: str) -> bool:
        if not mot_de_passe_clair or not self._mot_de_passe:
            return False
        return check_password_hash(self._mot_de_passe, mot_de_passe_clair)

    def se_deconnecter(self) -> str:
        return f"Déconnexion effectuée pour {self._email}"

    @abstractmethod
    def get_espace_url(self) -> str:
        pass


class Client(Utilisateur):
    def __init__(self, user_id: int, nom: str, email: str, mot_de_passe_hash: str, telephone: str):
        super().__init__(user_id, nom, email, mot_de_passe_hash, "client")
        self._telephone = telephone

    @property
    def telephone(self) -> str:
        return self._telephone

    def get_espace_url(self) -> str:
        return "/catalogue"


class Administrateur(Utilisateur):
    def __init__(
        self,
        user_id: int,
        nom: str,
        email: str,
        mot_de_passe_hash: str,
        niveau_permission: str = "FULL",
    ):
        super().__init__(user_id, nom, email, mot_de_passe_hash, "admin")
        self._niveau_permission = niveau_permission

    @property
    def niveau_permission(self) -> str:
        return self._niveau_permission

    def a_permission(self) -> bool:
        return self._niveau_permission in ("FULL", "MANAGER")

    def get_espace_url(self) -> str:
        return "/admin"


class Voiture:
    def __init__(
        self,
        id_voiture: int,
        marque: str,
        modele: str,
        immatriculation: str,
        prix_journalier: float,
        statut: str = "disponible",
        image_filename: str | None = None,
    ):
        self._id_voiture = id_voiture
        self._marque = marque
        self._modele = modele
        self._immatriculation = immatriculation
        self._prix_journalier = float(prix_journalier)
        self._statut = statut
        self._image_filename = image_filename

    @property
    def id_voiture(self) -> int:
        return self._id_voiture

    @property
    def marque(self) -> str:
        return self._marque

    @property
    def modele(self) -> str:
        return self._modele

    @property
    def immatriculation(self) -> str:
        return self._immatriculation

    @property
    def prix_journalier(self) -> float:
        return self._prix_journalier

    @property
    def statut(self) -> str:
        return self._statut

    @property
    def image_filename(self) -> str | None:
        return self._image_filename

    def verifier_disponibilite(
        self,
        date_debut: date,
        date_fin: date,
        reservations_existantes: list[dict],
    ) -> bool:
        if self._statut != "disponible":
            return False
        for resa in reservations_existantes:
            if resa["statut"] in ("en attente", "acceptee"):
                debut_ex = date.fromisoformat(resa["date_debut"])
                fin_ex = date.fromisoformat(resa["date_fin"])
                if date_debut <= fin_ex and date_fin >= debut_ex:
                    return False
        return True


class Reservation:
    def __init__(
        self,
        id_reservation: int | None,
        id_client: int,
        id_voiture: int,
        date_debut: date,
        date_fin: date,
        statut: str = "en attente",
        montant: float = 0.0,
        id_admin: int | None = None,
    ):
        self._id_reservation = id_reservation
        self._id_client = id_client
        self._id_voiture = id_voiture
        self._date_debut = date_debut
        self._date_fin = date_fin
        self._statut = statut
        self._montant = float(montant)
        self._id_admin = id_admin

    @property
    def id_reservation(self) -> int | None:
        return self._id_reservation

    @property
    def id_client(self) -> int:
        return self._id_client

    @property
    def id_voiture(self) -> int:
        return self._id_voiture

    @property
    def date_debut(self) -> date:
        return self._date_debut

    @property
    def date_fin(self) -> date:
        return self._date_fin

    @property
    def statut(self) -> str:
        return self._statut

    @property
    def montant(self) -> float:
        return self._montant

    @property
    def id_admin(self) -> int | None:
        return self._id_admin

    def calculer_montant(self, prix_journalier: float) -> float:
        nb_jours = (self._date_fin - self._date_debut).days
        if nb_jours < 1:
            nb_jours = 1
        self._montant = round(nb_jours * float(prix_journalier), 2)
        return self._montant

    def consulter_statut(self) -> str:
        return self._statut