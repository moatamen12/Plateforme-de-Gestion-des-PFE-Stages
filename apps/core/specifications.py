"""
Patron Spécification of diagramme of classes (socle commun) : a règle
métier = a object réutilisable and combinable.

    spec = SpecConflitSalle() & SpecConflitJury()
    if not spec.est_satisfaite_par(defense):
        raise ValidationError(spec.message)
"""

from django.utils.translation import gettext_lazy as _


class Specification:
    message = _("Règle non respectée.")

    def est_satisfaite_par(self, objet):
        raise NotImplementedError

    def __and__(self, autre):
        return _Et(self, autre)


class _Et(Specification):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def est_satisfaite_par(self, objet):
        for spec in (self.a, self.b):
            if not spec.est_satisfaite_par(objet):
                self.message = spec.message
                return False
        return True
