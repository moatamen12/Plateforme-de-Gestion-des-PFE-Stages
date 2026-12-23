"""
Outils d'interface for the templates : {% load ui %}

    {% icone "users" %}                       icône Heroicons (h-5 w-5 by default)
    {% icone "users" "h-4 w-4 text-slate-400" %}
    {{ form.field|tw }}                       widget stylé + attributs ARIA
    {{ user|initiales }}                      « Lina Haddad » → « LH »
    {{ notification.titre|relire }}           text enregistré en français → langue of lecteur
    {{ role.libelle|traduire }}               libellé en database (catalogue) → langue of lecteur
"""

from django import forms, template
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.translation import gettext

from apps.core.audit import LIBELLES_ACTIONS
from apps.core.icones import ICONES
from apps.core.textes import relire as relire_texte

register = template.Library()


@register.simple_tag
def icone(nom, classes="h-5 w-5"):
    interieur = ICONES.get(nom)
    if interieur is None:
        return ""
    return format_html(
        '<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" '
        'stroke-width="1.5" stroke="currentColor" aria-hidden="true" focusable="false" '
        'class="{}">{}</svg>',
        classes,
        mark_safe(interieur),  # contenu généré depuis Heroicons, not a saisie user
    )


@register.filter
def tw(champ):
    """Rend the widget with the classes of système of design and the attributs ARIA."""
    widget = champ.field.widget
    if isinstance(widget, forms.CheckboxInput):
        classes = "checkbox"
    elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
        classes = ""
    elif isinstance(widget, forms.FileInput):
        classes = "sr-only"  # the field file is habillé by a zone of dépôt
    else:
        classes = "input"
    attrs = {"class": classes}
    decrit_par = []
    if champ.help_text:
        decrit_par.append(f"{champ.auto_id}_aide")
    if champ.errors:
        attrs["class"] += " input-erreur"
        attrs["aria-invalid"] = "true"
        decrit_par.append(f"{champ.auto_id}_erreur")
    if decrit_par:
        attrs["aria-describedby"] = " ".join(decrit_par)
    return champ.as_widget(attrs=attrs)


@register.filter
def est_case(champ):
    return isinstance(champ.field.widget, forms.CheckboxInput)


@register.filter
def est_large(champ):
    """fields which occupent all the largeur d'a grille à 2 colonnes."""
    return isinstance(champ.field.widget, (forms.Textarea, forms.CheckboxSelectMultiple, forms.FileInput))


@register.filter
def initiales(utilisateur):
    nom = getattr(utilisateur, "nom_complet", "") or getattr(utilisateur, "email", "") or "?"
    mots = [m for m in nom.replace("-", " ").split() if m]
    return "".join(m[0] for m in mots[:2]).upper() or "?"


@register.filter
def get_item(dictionnaire, cle):
    """{{ compteurs|get_item:code }} — lecture d'a dictionary by key variable."""
    if not hasattr(dictionnaire, "get"):
        return None
    return dictionnaire.get(cle)


@register.filter
def libelle_action(code):
    """code d'audit (ECHEC_CONNEXION) → libellé lisible (« failure of connexion »)."""
    return LIBELLES_ACTIONS.get(code, code)


@register.filter
def relire(texte):
    """text enregistré by the platform (notification, log, motif), in the langue of lecteur."""
    return relire_texte(texte)


@register.filter
def traduire(libelle):
    """Libellé français connu of code but lu en database ; utile là where {% trans variable %} not va not."""
    return gettext(str(libelle)) if libelle else ""
