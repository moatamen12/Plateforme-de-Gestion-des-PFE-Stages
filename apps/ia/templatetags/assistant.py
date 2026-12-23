from django import template
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import TypeUtilisateur
from apps.ia.fournisseurs import gemini_configure
from apps.ia.views import LONGUEUR_QUESTION

register = template.Library()

# Questions proposées à l'ouverture, selon the type of Account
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
    Bouton flottant and panneau of l'assistant, for all Account connecté.
    `masquer_sur_telephone` : for a page whose the bottom of l'écran is already pris (messagerie).
    """
    user = context["user"]
    return {
        "csrf_token": context.get("csrf_token"), "gemini": gemini_configure(), "longueur_max": LONGUEUR_QUESTION,
        "questions": QUESTIONS.get(user.type_utilisateur, AUTRES), "masquer_sur_telephone": masquer_sur_telephone,
    }
