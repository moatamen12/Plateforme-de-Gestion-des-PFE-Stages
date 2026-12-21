import itertools

import factory

from apps.accounts.models import (
    AgentAdministratif,
    AttributionRole,
    Departement,
    Enseignant,
    Etudiant,
    Filiere,
    PorteeRole,
    Role,
    Service,
)

MOT_DE_PASSE = "motdepasse-test"
_compteur = itertools.count(1)  # partagé entre tous les types de compte (unicité email/matricule)


class DepartementFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Departement
        django_get_or_create = ("code",)

    code = factory.Sequence(lambda n: f"D{n}")
    nom = factory.LazyAttribute(lambda o: f"Département {o.code}")


class FiliereFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Filiere
        django_get_or_create = ("code",)

    code = factory.Sequence(lambda n: f"F{n}")
    nom = factory.LazyAttribute(lambda o: f"Filière {o.code}")
    niveau = "M2"
    departement = factory.SubFactory(DepartementFactory)


class _CompteFactory(factory.django.DjangoModelFactory):
    nom_complet = factory.Faker("name", locale="fr_FR")
    email = factory.LazyFunction(lambda: f"user{next(_compteur)}@test.local")
    matricule = factory.LazyFunction(lambda: f"M{next(_compteur):05d}")

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        return model_class.objects.create_user(*args, password=MOT_DE_PASSE, **kwargs)


class EtudiantFactory(_CompteFactory):
    class Meta:
        model = Etudiant

    filiere = factory.SubFactory(FiliereFactory)
    moyenne = 12


class EnseignantFactory(_CompteFactory):
    class Meta:
        model = Enseignant

    departement = factory.SubFactory(DepartementFactory)


class AgentFactory(_CompteFactory):
    class Meta:
        model = AgentAdministratif

    service = Service.SYSTEME


def donner_role(user, code, portee=PorteeRole.FACULTE, cible=None, **champs):
    """Attribue un rôle ; `cible` = Departement ou Filiere selon la portée."""
    return AttributionRole.objects.create(
        utilisateur=user,
        role=Role.objects.get(code=code),
        portee=portee,
        departement=cible if portee == PorteeRole.DEPARTEMENT else None,
        filiere=cible if portee == PorteeRole.FILIERE else None,
        **champs,
    )
