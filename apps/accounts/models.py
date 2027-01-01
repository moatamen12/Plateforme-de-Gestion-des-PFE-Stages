"""
Paquetage ① of diagramme of classes : users, organisation and RBAC.
 
Héritage user → Etudiant / teacher / AgentAdministratif /
ContactEntreprise / RepresentantIncubateur : héritage multi-table
(a table by class, PK = FK vers accounts_utilisateur), as the schéma SQL.
"""
 
import datetime
 
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
 
# --- Énumérations -----------------------------------------------------------
 
 
class TypeUtilisateur(models.TextChoices):
    ETUDIANT = "ETUDIANT", _("Étudiant")
    ENSEIGNANT = "ENSEIGNANT", _("Enseignant")
    AGENT = "AGENT", _("Agent administratif")
    CONTACT_ENTREPRISE = "CONTACT_ENTREPRISE", _("Contact entreprise")
    REPRESENTANT_INCUBATEUR = "REPRESENTANT_INCUBATEUR", _("Représentant incubateur")
 
 
class TypeRole(models.TextChoices):
    ENSEIGNANT = "ENSEIGNANT", _("Enseignant")
    ETUDIANT = "ETUDIANT", _("Étudiant")
    CHEF_DEPARTEMENT = "CHEF_DEPARTEMENT", _("Chef de département")
    RESPONSABLE_FILIERE = "RESPONSABLE_FILIERE", _("Responsable de filière")
    VICE_DOYEN = "VICE_DOYEN", _("Vice-doyen chargé de la pédagogie")
    DOYEN = "DOYEN", _("Doyen")
    RESPONSABLE_STAGES = "RESPONSABLE_STAGES", _("Responsable des stages")
    RESPONSABLE_BIBLIOTHEQUE = "RESPONSABLE_BIBLIOTHEQUE", _("Responsable de la bibliothèque")
    RESPONSABLE_INCUBATEUR = "RESPONSABLE_INCUBATEUR", _("Responsable de l'incubateur")
    AGENT_SCOLARITE = "AGENT_SCOLARITE", _("Agent de scolarité")
    AGENT_COMPTABILITE = "AGENT_COMPTABILITE", _("Agent de comptabilité")
    ADMINISTRATEUR = "ADMINISTRATEUR", _("Administrateur")
    ENTREPRISE = "ENTREPRISE", _("Entreprise d'accueil")


# Rôles possibles pour chaque type de compte. Seul un enseignant peut en avoir plusieurs à la fois.
ROLES_BUREAU = {TypeRole.RESPONSABLE_BIBLIOTHEQUE, TypeRole.AGENT_COMPTABILITE}  # personnel administratif seulement
ROLES_PAR_TYPE = {
    TypeUtilisateur.ETUDIANT: {TypeRole.ETUDIANT},
    TypeUtilisateur.CONTACT_ENTREPRISE: {TypeRole.ENTREPRISE},
    TypeUtilisateur.REPRESENTANT_INCUBATEUR: {TypeRole.RESPONSABLE_INCUBATEUR},
    TypeUtilisateur.ENSEIGNANT: set(TypeRole) - ROLES_BUREAU - {
        TypeRole.ADMINISTRATEUR, TypeRole.ETUDIANT, TypeRole.ENTREPRISE},
    TypeUtilisateur.AGENT: ROLES_BUREAU | {TypeRole.ADMINISTRATEUR},
    "": {TypeRole.ADMINISTRATEUR},  # compte technique (createsuperuser)
}
 
 
class PorteeRole(models.TextChoices):
    FACULTE = "FACULTE", _("Faculté")
    DEPARTEMENT = "DEPARTEMENT", _("Département")
    FILIERE = "FILIERE", _("Filière")
 
 
class Service(models.TextChoices):
    SCOLARITE = "SCOLARITE", _("Scolarité")
    COMPTABILITE = "COMPTABILITE", _("Comptabilité")
    BIBLIOTHEQUE = "BIBLIOTHEQUE", _("Bibliothèque")
    STAGES = "STAGES", _("Stages")
    SYSTEME = "SYSTEME", _("Système")
 
 
# --- Organisation -----------------------------------------------------------
 
 
class Departement(models.Model):
    code = models.CharField(max_length=20, unique=True)
    nom = models.CharField(max_length=150)
 
    class Meta:
        ordering = ["code"]
        verbose_name = _("département")
 
    def __str__(self):
        return f"{self.code} — {self.nom}"
 
 
class Filiere(models.Model):
    code = models.CharField(max_length=20, unique=True)
    nom = models.CharField(max_length=150)
    niveau = models.CharField(max_length=20, help_text=_("L3, M1, M2…"))
    departement = models.ForeignKey(
        Departement, on_delete=models.PROTECT, related_name="filieres", verbose_name=_("département")
    )
 
    class Meta:
        ordering = ["departement__code", "code"]
        verbose_name = _("filière")
 
    def __str__(self):
        return f"{self.code} ({self.niveau})"
 
 
# --- users -----------------------------------------------------------
 
 
class UtilisateurManager(BaseUserManager):
    """Hérité by the sous-classes : Etudiant.objects.create_user(...) crée the deux lines."""
 
    use_in_migrations = True
 
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("L'email est obligatoire.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user
 
    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("nom_complet", "Administrateur")
        return self.create_user(email, password, **extra)
 
 
class Utilisateur(AbstractBaseUser, PermissionsMixin):
    """class abstraite of diagramme (concrète ici for l'héritage multi-table)."""
 
    TYPE = None  # redéfini by each sous-classe
 
    matricule = models.CharField(max_length=30, unique=True, null=True, blank=True)
    nom_complet = models.CharField(_("nom complet"), max_length=150)
    email = models.EmailField(unique=True)
    is_active = models.BooleanField(_("actif"), default=True)
    is_staff = models.BooleanField(
        _("accès à l'admin Django"), default=False,
        help_text=_("Accès au back-office technique /admin/."),
    )
    type_utilisateur = models.CharField(
        _("type"), max_length=30, choices=TypeUtilisateur.choices, blank=True,
        help_text=_("Vide pour un compte purement technique (superutilisateur)."),
    )
    date_creation = models.DateTimeField(_("créé le"), default=timezone.now)
 
    objects = UtilisateurManager()
 
    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["nom_complet"]
 
    class Meta:
        ordering = ["nom_complet"]
        verbose_name = _("utilisateur")
 
    def __str__(self):
        return f"{self.nom_complet} <{self.email}>"
 
    def save(self, *args, **kwargs):
        if self.TYPE and not self.type_utilisateur:
            self.type_utilisateur = self.TYPE
        if self.matricule == "":
            self.matricule = None  # unicité : multiple accounts without matricule
        super().save(*args, **kwargs)
 
    def get_full_name(self):
        return self.nom_complet
 
    def get_short_name(self):
        return self.nom_complet.split(" ")[0] if self.nom_complet else self.email
 
    # methods of diagramme
    def s_authentifier(self, mdp):
        return self.is_active and self.check_password(mdp)
 
    def a_droit(self, code_permission, cible=None):
        from .rbac import a_droit
 
        return a_droit(self, code_permission, cible)
 
    def a_role(self, *codes):
        from .rbac import codes_roles_actifs
 
        return bool(codes_roles_actifs(self) & set(codes))
 
    def roles_permis(self):
        """Codes des rôles que ce type de compte peut avoir."""
        if self.is_superuser and self.type_utilisateur == TypeUtilisateur.AGENT:
            return {TypeRole.ADMINISTRATEUR}
        return ROLES_PAR_TYPE[self.type_utilisateur]
 
    def roles_attribuables(self):
        """Codes proposés dans « Attribuer un rôle », selon les rôles déjà en cours ou à venir."""
        permis = self.roles_permis()
        actuels = set(self.attributions.non_terminees().values_list("role__code", flat=True))
        if self.type_utilisateur == TypeUtilisateur.ENSEIGNANT:
            return permis - ({TypeRole.ENSEIGNANT} & actuels)
        # Un agent peut avoir le même rôle dans deux départements, mais pas deux rôles différents.
        return permis & actuels & ROLES_BUREAU if actuels else permis
 
    def roles_actifs(self):
        from .rbac import attributions_actives
 
        return Role.objects.filter(attributions__in=attributions_actives(self)).distinct()
 
    @property
    def profil(self):
        """L'object of the sous-classe (Etudiant, teacher…) or None."""
        attribut = {
            TypeUtilisateur.ETUDIANT: "etudiant",
            TypeUtilisateur.ENSEIGNANT: "enseignant",
            TypeUtilisateur.AGENT: "agentadministratif",
            TypeUtilisateur.CONTACT_ENTREPRISE: "contactentreprise",
            TypeUtilisateur.REPRESENTANT_INCUBATEUR: "representantincubateur",
        }.get(self.type_utilisateur)
        if attribut is None:
            return None
        if self.__class__ is not Utilisateur:
            return self
        return getattr(self, attribut, None)
 
 
class Etudiant(Utilisateur):
    TYPE = TypeUtilisateur.ETUDIANT
 
    moyenne = models.DecimalField(
        max_digits=4, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(20)],
    )
    rang = models.PositiveIntegerField(null=True, blank=True)
    filiere = models.ForeignKey(
        Filiere, on_delete=models.PROTECT, related_name="etudiants", verbose_name=_("filière")
    )
 
    class Meta:
        verbose_name = _("étudiant")
 
 
class Enseignant(Utilisateur):
    TYPE = TypeUtilisateur.ENSEIGNANT
 
    grade = models.CharField(max_length=50, blank=True, help_text=_("MAA, MCB, MCA, Professeur…"))
    charge_max = models.PositiveIntegerField(
        _("charge maximale"), default=4, help_text=_("Nombre maximal de projets encadrés en parallèle.")
    )
    departement = models.ForeignKey(
        Departement, on_delete=models.PROTECT, related_name="enseignants", verbose_name=_("département")
    )
 
    class Meta:
        verbose_name = _("enseignant")
 
 
class AgentAdministratif(Utilisateur):
    TYPE = TypeUtilisateur.AGENT
 
    service = models.CharField(max_length=20, choices=Service.choices)
    fonction = models.CharField(max_length=100, blank=True)
 
    class Meta:
        verbose_name = _("agent administratif")
 
 
class ContactEntreprise(Utilisateur):
    TYPE = TypeUtilisateur.CONTACT_ENTREPRISE
 
    poste = models.CharField(max_length=100, blank=True)
    entreprise = models.ForeignKey(
        "stages.Entreprise", on_delete=models.PROTECT, related_name="contacts"
    )
 
    class Meta:
        verbose_name = _("contact entreprise")
 
 
class RepresentantIncubateur(Utilisateur):
    TYPE = TypeUtilisateur.REPRESENTANT_INCUBATEUR
 
    organisme = models.CharField(max_length=150, blank=True)
 
    class Meta:
        verbose_name = _("représentant incubateur")
 
 
# --- RBAC -------------------------------------------------------------------
 
 
class Permission(models.Model):
    """Droit fonctionnel (ex. « topic.publier »). Distinct of auth.permission."""
 
    code = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=255, blank=True)
 
    class Meta:
        ordering = ["code"]
        verbose_name = _("permission")
 
    def __str__(self):
        return self.code
 
 
class Role(models.Model):
    code = models.CharField(max_length=30, choices=TypeRole.choices, unique=True)
    libelle = models.CharField(_("libellé"), max_length=100)
    permissions = models.ManyToManyField(Permission, blank=True, related_name="roles")
 
    class Meta:
        ordering = ["libelle"]
        verbose_name = _("rôle")
 
    def __str__(self):
        return self.libelle
 
 
class AttributionRoleQuerySet(models.QuerySet):
    def actives(self, date=None):
        date = date or timezone.localdate()
        return self.filter(
            Q(date_debut__lte=date) & (Q(date_fin__isnull=True) | Q(date_fin__gte=date))
        )
 
    def non_terminees(self, date=None):
        """Attributions en cours ou à venir."""
        return self.filter(Q(date_fin__isnull=True) | Q(date_fin__gte=date or timezone.localdate()))
 
 
class AttributionRole(models.Model):
    """
    a role détenu by a user, on a portée, pendant a period.
    {xor} portée : FACULTE → none lien ; DEPARTEMENT → departement ; FILIERE → filiere.
    """
 
    utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="attributions")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="attributions", verbose_name=_("rôle"))
    portee = models.CharField(_("portée"), max_length=20, choices=PorteeRole.choices)
    departement = models.ForeignKey(
        Departement, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("département")
    )
    filiere = models.ForeignKey(
        Filiere, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("filière")
    )
    date_debut = models.DateField(_("début"), default=timezone.localdate)
    date_fin = models.DateField(_("fin"), null=True, blank=True)
 
    objects = AttributionRoleQuerySet.as_manager()
 
    class Meta:
        ordering = ["-date_debut"]
        verbose_name = _("attribution de rôle")
        verbose_name_plural = _("attributions de rôle")
        constraints = [
            models.CheckConstraint(
                name="ck_ar_portee",
                condition=(
                    Q(portee="FACULTE", departement__isnull=True, filiere__isnull=True)
                    | Q(portee="DEPARTEMENT", departement__isnull=False, filiere__isnull=True)
                    | Q(portee="FILIERE", departement__isnull=True, filiere__isnull=False)
                ),
            ),
            models.CheckConstraint(
                name="ck_ar_dates",
                condition=Q(date_fin__isnull=True) | Q(date_fin__gte=models.F("date_debut")),
            ),
        ]
 
    def __str__(self):
        return f"{self.role} — {self.libelle_portee}"
 
    @property
    def libelle_portee(self):
        if self.portee == PorteeRole.DEPARTEMENT:
            return gettext("Département %(code)s") % {"code": self.departement.code}
        if self.portee == PorteeRole.FILIERE:
            return gettext("Filière %(code)s") % {"code": self.filiere.code}
        return gettext("Faculté")
 
    def clean(self):
        erreurs = {}
        if self.portee == PorteeRole.FACULTE:
            if self.departement_id or self.filiere_id:
                erreurs["portee"] = _("Une portée Faculté ne cible ni département ni filière.")
        elif self.portee == PorteeRole.DEPARTEMENT:
            if not self.departement_id:
                erreurs["departement"] = _("Choisissez le département.")
            if self.filiere_id:
                erreurs["filiere"] = _("Laissez la filière vide pour une portée Département.")
        elif self.portee == PorteeRole.FILIERE:
            if not self.filiere_id:
                erreurs["filiere"] = _("Choisissez la filière.")
            if self.departement_id:
                erreurs["departement"] = _("Laissez le département vide pour une portée Filière.")
        if self.date_fin and self.date_debut and self.date_fin < self.date_debut:
            erreurs["date_fin"] = _("La date de fin précède la date de début.")
        if not erreurs and self.role_id and self.utilisateur_id and self.date_debut:
            # Les autres rôles du compte pendant la même période
            autres = (AttributionRole.objects.exclude(pk=self.pk).filter(utilisateur_id=self.utilisateur_id)
                      .non_terminees(self.date_debut))
            if self.date_fin:
                autres = autres.filter(date_debut__lte=self.date_fin)
            if self.role.code not in self.utilisateur.roles_permis():
                erreurs["role"] = _("Ce type de compte ne peut pas avoir ce rôle.")
            elif (self.utilisateur.type_utilisateur != TypeUtilisateur.ENSEIGNANT
                  and autres.exclude(role_id=self.role_id).exists()):
                erreurs["role"] = _("Seul un enseignant peut avoir plusieurs rôles : retirez d'abord le rôle actuel.")
            elif autres.filter(role_id=self.role_id, portee=self.portee, departement_id=self.departement_id,
                               filiere_id=self.filiere_id).exists():
                erreurs["role"] = _("Cet utilisateur a déjà ce rôle sur cette portée.")
        if erreurs:
            raise ValidationError(erreurs)
 
    def terminer(self):
        """Retire le rôle dès aujourd'hui. Un rôle jamais entré en vigueur est supprimé, sinon il reste dans l'historique."""
        aujourd_hui = timezone.localdate()
        if self.date_debut >= aujourd_hui:
            self.delete()
        else:
            self.date_fin = aujourd_hui - datetime.timedelta(days=1)
            self.save(update_fields=["date_fin"])
 
    def est_active(self, date=None):
        date = date or timezone.localdate()
        return self.date_debut <= date and (self.date_fin is None or date <= self.date_fin)
 
    def est_terminee(self):
        return self.date_fin is not None and self.date_fin < timezone.localdate()
 


# """
# Paquetage ① of diagramme of classes : users, organisation and RBAC.

# Héritage user → Etudiant / teacher / AgentAdministratif /
# ContactEntreprise / RepresentantIncubateur : héritage multi-table
# (a table by class, PK = FK vers accounts_utilisateur), as the schéma SQL.
# """


# from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
# from django.core.exceptions import ValidationError
# from django.core.validators import MaxValueValidator, MinValueValidator
# from django.db import models
# from django.db.models import Q
# from django.utils import timezone
# from django.utils.translation import gettext
# from django.utils.translation import gettext_lazy as _

# # --- Énumérations -----------------------------------------------------------


# class TypeUtilisateur(models.TextChoices):
#     ETUDIANT = "ETUDIANT", _("Étudiant")
#     ENSEIGNANT = "ENSEIGNANT", _("Enseignant")
#     AGENT = "AGENT", _("Agent administratif")
#     CONTACT_ENTREPRISE = "CONTACT_ENTREPRISE", _("Contact entreprise")
#     REPRESENTANT_INCUBATEUR = "REPRESENTANT_INCUBATEUR", _("Représentant incubateur")


# class TypeRole(models.TextChoices):
#     ENSEIGNANT = "ENSEIGNANT", _("Enseignant")
#     ETUDIANT = "ETUDIANT", _("Étudiant")
#     CHEF_DEPARTEMENT = "CHEF_DEPARTEMENT", _("Chef de département")
#     RESPONSABLE_FILIERE = "RESPONSABLE_FILIERE", _("Responsable de filière")
#     VICE_DOYEN = "VICE_DOYEN", _("Vice-doyen chargé de la pédagogie")
#     DOYEN = "DOYEN", _("Doyen")
#     RESPONSABLE_STAGES = "RESPONSABLE_STAGES", _("Responsable des stages")
#     RESPONSABLE_BIBLIOTHEQUE = "RESPONSABLE_BIBLIOTHEQUE", _("Responsable de la bibliothèque")
#     RESPONSABLE_INCUBATEUR = "RESPONSABLE_INCUBATEUR", _("Responsable de l'incubateur")
#     AGENT_SCOLARITE = "AGENT_SCOLARITE", _("Agent de scolarité")
#     AGENT_COMPTABILITE = "AGENT_COMPTABILITE", _("Agent de comptabilité")
#     ADMINISTRATEUR = "ADMINISTRATEUR", _("Administrateur")
#     ENTREPRISE = "ENTREPRISE", _("Entreprise d'accueil")


# class PorteeRole(models.TextChoices):
#     FACULTE = "FACULTE", _("Faculté")
#     DEPARTEMENT = "DEPARTEMENT", _("Département")
#     FILIERE = "FILIERE", _("Filière")


# class Service(models.TextChoices):
#     SCOLARITE = "SCOLARITE", _("Scolarité")
#     COMPTABILITE = "COMPTABILITE", _("Comptabilité")
#     BIBLIOTHEQUE = "BIBLIOTHEQUE", _("Bibliothèque")
#     STAGES = "STAGES", _("Stages")
#     SYSTEME = "SYSTEME", _("Système")


# # --- Organisation -----------------------------------------------------------


# class Departement(models.Model):
#     code = models.CharField(max_length=20, unique=True)
#     nom = models.CharField(max_length=150)

#     class Meta:
#         ordering = ["code"]
#         verbose_name = _("département")

#     def __str__(self):
#         return f"{self.code} — {self.nom}"


# class Filiere(models.Model):
#     code = models.CharField(max_length=20, unique=True)
#     nom = models.CharField(max_length=150)
#     niveau = models.CharField(max_length=20, help_text=_("L3, M1, M2…"))
#     departement = models.ForeignKey(
#         Departement, on_delete=models.PROTECT, related_name="filieres", verbose_name=_("département")
#     )

#     class Meta:
#         ordering = ["departement__code", "code"]
#         verbose_name = _("filière")

#     def __str__(self):
#         return f"{self.code} ({self.niveau})"


# # --- users -----------------------------------------------------------


# class UtilisateurManager(BaseUserManager):
#     """Hérité by the sous-classes : Etudiant.objects.create_user(...) crée the deux lines."""

#     use_in_migrations = True

#     def create_user(self, email, password=None, **extra):
#         if not email:
#             raise ValueError("L'email est obligatoire.")
#         user = self.model(email=self.normalize_email(email).lower(), **extra)
#         user.set_password(password)
#         user.save(using=self._db)
#         return user

#     def create_superuser(self, email, password=None, **extra):
#         extra.setdefault("is_staff", True)
#         extra.setdefault("is_superuser", True)
#         extra.setdefault("nom_complet", "Administrateur")
#         return self.create_user(email, password, **extra)


# class Utilisateur(AbstractBaseUser, PermissionsMixin):
#     """class abstraite of diagramme (concrète ici for l'héritage multi-table)."""

#     TYPE = None  # redéfini by each sous-classe

#     matricule = models.CharField(max_length=30, unique=True, null=True, blank=True)
#     nom_complet = models.CharField(_("nom complet"), max_length=150)
#     email = models.EmailField(unique=True)
#     is_active = models.BooleanField(_("actif"), default=True)
#     is_staff = models.BooleanField(
#         _("accès à l'admin Django"), default=False,
#         help_text=_("Accès au back-office technique /admin/."),
#     )
#     type_utilisateur = models.CharField(
#         _("type"), max_length=30, choices=TypeUtilisateur.choices, blank=True,
#         help_text=_("Vide pour un compte purement technique (superutilisateur)."),
#     )
#     date_creation = models.DateTimeField(_("créé le"), default=timezone.now)

#     objects = UtilisateurManager()

#     USERNAME_FIELD = "email"
#     EMAIL_FIELD = "email"
#     REQUIRED_FIELDS = ["nom_complet"]

#     class Meta:
#         ordering = ["nom_complet"]
#         verbose_name = _("utilisateur")

#     def __str__(self):
#         return f"{self.nom_complet} <{self.email}>"

#     def save(self, *args, **kwargs):
#         if self.TYPE and not self.type_utilisateur:
#             self.type_utilisateur = self.TYPE
#         if self.matricule == "":
#             self.matricule = None  # unicité : multiple accounts without matricule
#         super().save(*args, **kwargs)

#     def get_full_name(self):
#         return self.nom_complet

#     def get_short_name(self):
#         return self.nom_complet.split(" ")[0] if self.nom_complet else self.email

#     # methods of diagramme
#     def s_authentifier(self, mdp):
#         return self.is_active and self.check_password(mdp)

#     def a_droit(self, code_permission, cible=None):
#         from .rbac import a_droit

#         return a_droit(self, code_permission, cible)

#     def a_role(self, *codes):
#         from .rbac import codes_roles_actifs

#         return bool(codes_roles_actifs(self) & set(codes))

#     def roles_actifs(self):
#         from .rbac import attributions_actives

#         return Role.objects.filter(attributions__in=attributions_actives(self)).distinct()

#     @property
#     def profil(self):
#         """L'object of the sous-classe (Etudiant, teacher…) or None."""
#         attribut = {
#             TypeUtilisateur.ETUDIANT: "etudiant",
#             TypeUtilisateur.ENSEIGNANT: "enseignant",
#             TypeUtilisateur.AGENT: "agentadministratif",
#             TypeUtilisateur.CONTACT_ENTREPRISE: "contactentreprise",
#             TypeUtilisateur.REPRESENTANT_INCUBATEUR: "representantincubateur",
#         }.get(self.type_utilisateur)
#         if attribut is None:
#             return None
#         if self.__class__ is not Utilisateur:
#             return self
#         return getattr(self, attribut, None)


# class Etudiant(Utilisateur):
#     TYPE = TypeUtilisateur.ETUDIANT

#     moyenne = models.DecimalField(
#         max_digits=4, decimal_places=2, null=True, blank=True,
#         validators=[MinValueValidator(0), MaxValueValidator(20)],
#     )
#     rang = models.PositiveIntegerField(null=True, blank=True)
#     filiere = models.ForeignKey(
#         Filiere, on_delete=models.PROTECT, related_name="etudiants", verbose_name=_("filière")
#     )

#     class Meta:
#         verbose_name = _("étudiant")


# class Enseignant(Utilisateur):
#     TYPE = TypeUtilisateur.ENSEIGNANT

#     grade = models.CharField(max_length=50, blank=True, help_text=_("MAA, MCB, MCA, Professeur…"))
#     charge_max = models.PositiveIntegerField(
#         _("charge maximale"), default=4, help_text=_("Nombre maximal de projets encadrés en parallèle.")
#     )
#     departement = models.ForeignKey(
#         Departement, on_delete=models.PROTECT, related_name="enseignants", verbose_name=_("département")
#     )

#     class Meta:
#         verbose_name = _("enseignant")


# class AgentAdministratif(Utilisateur):
#     TYPE = TypeUtilisateur.AGENT

#     service = models.CharField(max_length=20, choices=Service.choices)
#     fonction = models.CharField(max_length=100, blank=True)

#     class Meta:
#         verbose_name = _("agent administratif")


# class ContactEntreprise(Utilisateur):
#     TYPE = TypeUtilisateur.CONTACT_ENTREPRISE

#     poste = models.CharField(max_length=100, blank=True)
#     entreprise = models.ForeignKey(
#         "stages.Entreprise", on_delete=models.PROTECT, related_name="contacts"
#     )

#     class Meta:
#         verbose_name = _("contact entreprise")


# class RepresentantIncubateur(Utilisateur):
#     TYPE = TypeUtilisateur.REPRESENTANT_INCUBATEUR

#     organisme = models.CharField(max_length=150, blank=True)

#     class Meta:
#         verbose_name = _("représentant incubateur")


# # --- RBAC -------------------------------------------------------------------


# class Permission(models.Model):
#     """Droit fonctionnel (ex. « topic.publier »). Distinct of auth.permission."""

#     code = models.CharField(max_length=80, unique=True)
#     description = models.CharField(max_length=255, blank=True)

#     class Meta:
#         ordering = ["code"]
#         verbose_name = _("permission")

#     def __str__(self):
#         return self.code


# class Role(models.Model):
#     code = models.CharField(max_length=30, choices=TypeRole.choices, unique=True)
#     libelle = models.CharField(_("libellé"), max_length=100)
#     permissions = models.ManyToManyField(Permission, blank=True, related_name="roles")

#     class Meta:
#         ordering = ["libelle"]
#         verbose_name = _("rôle")

#     def __str__(self):
#         return self.libelle


# class AttributionRoleQuerySet(models.QuerySet):
#     def actives(self, date=None):
#         date = date or timezone.localdate()
#         return self.filter(
#             Q(date_debut__lte=date) & (Q(date_fin__isnull=True) | Q(date_fin__gte=date))
#         )


# class AttributionRole(models.Model):
#     """
#     a role détenu by a user, on a portée, pendant a period.
#     {xor} portée : FACULTE → none lien ; DEPARTEMENT → departement ; FILIERE → filiere.
#     """

#     utilisateur = models.ForeignKey(Utilisateur, on_delete=models.CASCADE, related_name="attributions")
#     role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="attributions", verbose_name=_("rôle"))
#     portee = models.CharField(_("portée"), max_length=20, choices=PorteeRole.choices)
#     departement = models.ForeignKey(
#         Departement, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("département")
#     )
#     filiere = models.ForeignKey(
#         Filiere, on_delete=models.CASCADE, null=True, blank=True, verbose_name=_("filière")
#     )
#     date_debut = models.DateField(_("début"), default=timezone.localdate)
#     date_fin = models.DateField(_("fin"), null=True, blank=True)

#     objects = AttributionRoleQuerySet.as_manager()

#     class Meta:
#         ordering = ["-date_debut"]
#         verbose_name = _("attribution de rôle")
#         verbose_name_plural = _("attributions de rôle")
#         constraints = [
#             models.CheckConstraint(
#                 name="ck_ar_portee",
#                 condition=(
#                     Q(portee="FACULTE", departement__isnull=True, filiere__isnull=True)
#                     | Q(portee="DEPARTEMENT", departement__isnull=False, filiere__isnull=True)
#                     | Q(portee="FILIERE", departement__isnull=True, filiere__isnull=False)
#                 ),
#             ),
#             models.CheckConstraint(
#                 name="ck_ar_dates",
#                 condition=Q(date_fin__isnull=True) | Q(date_fin__gte=models.F("date_debut")),
#             ),
#         ]

#     def __str__(self):
#         return f"{self.role} — {self.libelle_portee}"

#     @property
#     def libelle_portee(self):
#         if self.portee == PorteeRole.DEPARTEMENT:
#             return gettext("Département %(code)s") % {"code": self.departement.code}
#         if self.portee == PorteeRole.FILIERE:
#             return gettext("Filière %(code)s") % {"code": self.filiere.code}
#         return gettext("Faculté")

#     def clean(self):
#         erreurs = {}
#         if self.portee == PorteeRole.FACULTE:
#             if self.departement_id or self.filiere_id:
#                 erreurs["portee"] = _("Une portée Faculté ne cible ni département ni filière.")
#         elif self.portee == PorteeRole.DEPARTEMENT:
#             if not self.departement_id:
#                 erreurs["departement"] = _("Choisissez le département.")
#             if self.filiere_id:
#                 erreurs["filiere"] = _("Laissez la filière vide pour une portée Département.")
#         elif self.portee == PorteeRole.FILIERE:
#             if not self.filiere_id:
#                 erreurs["filiere"] = _("Choisissez la filière.")
#             if self.departement_id:
#                 erreurs["departement"] = _("Laissez le département vide pour une portée Filière.")
#         if self.date_fin and self.date_debut and self.date_fin < self.date_debut:
#             erreurs["date_fin"] = _("La date de fin précède la date de début.")
#         if erreurs:
#             raise ValidationError(erreurs)

#     def est_active(self, date=None):
#         date = date or timezone.localdate()
#         return self.date_debut <= date and (self.date_fin is None or date <= self.date_fin)



