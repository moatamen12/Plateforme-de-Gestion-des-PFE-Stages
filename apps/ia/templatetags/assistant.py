from django import template
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import TypeUtilisateur
from apps.ia.fournisseurs import gemini_configure
from apps.ia.views import LONGUEUR_QUESTION

register = template.Library()

# Questions proposées à l'ouverture, selon le type de compte
QUESTIONS = {
    TypeUtilisateur.ETUDIANT: [_("Quelles sont mes échéances ?"), _("Comment former un binôme ?"),
                               _("Quand est ma soutenance ?"), _("Comment demander un stage ?")],
    TypeUtilisateur.ENSEIGNANT: [_("Quels projets sont en retard ?"), _("Quelles sont mes tâches à faire ?"),
                                 _("Quand ferme la campagne ?")],
}
AUTRES = [_("Quelles sont mes tâches à faire ?"), _("Quand ferme la campagne ?"),
          _("Comment les sujets classiques sont-ils attribués ?")]


@register.inclusion_tag("ia/partials/widget.html", takes_context=True)
def assistant(context, masquer_sur_telephone=False):
    """
    Bouton flottant et panneau de l'assistant, pour tout compte connecté.
    `masquer_sur_telephone` : pour une page dont le bas de l'écran est déjà pris (messagerie).
    """
    user = context["user"]
    return {
        "csrf_token": context.get("csrf_token"), "gemini": gemini_configure(), "longueur_max": LONGUEUR_QUESTION,
        "questions": QUESTIONS.get(user.type_utilisateur, AUTRES), "masquer_sur_telephone": masquer_sur_telephone,
    }
