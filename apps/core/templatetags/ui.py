"""Filtres d'interface : {% load ui %} puis {{ form.champ|tw }}."""

from django import forms, template

register = template.Library()

CHAMP = (
    "mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm "
    "focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
)
CASE = "h-4 w-4 rounded border-slate-300 text-indigo-600"


@register.filter
def tw(champ):
    """Rend le widget d'un champ de formulaire avec les classes Tailwind."""
    widget = champ.field.widget
    if isinstance(widget, forms.CheckboxInput):
        classes = CASE
    elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
        classes = ""
    elif isinstance(widget, forms.FileInput):
        classes = "mt-1 block w-full text-sm"
    else:
        classes = CHAMP
    if champ.errors:
        classes += " border-red-400"
    return champ.as_widget(attrs={"class": classes})


@register.filter
def est_case(champ):
    return isinstance(champ.field.widget, forms.CheckboxInput)
