import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_francais_par_defaut(client):
    page = client.get(reverse("login")).content.decode()
    assert 'lang="fr"' in page and 'dir="ltr"' in page
    assert "Se connecter" in page and "العربية" in page  # bouton vers l'arabe


def test_bouton_bascule_en_arabe_rtl_puis_retour(client):
    r = client.post(reverse("set_language"), {"language": "ar", "next": reverse("login")})
    assert r.status_code == 302 and r.url == reverse("login")
    page = client.get(reverse("login")).content.decode()
    assert 'lang="ar"' in page and 'dir="rtl"' in page
    assert "دخول" in page and "Se connecter" not in page
    assert "Français" in page  # the bouton propose maintenant the français

    client.post(reverse("set_language"), {"language": "fr", "next": reverse("login")})
    assert 'dir="ltr"' in client.get(reverse("login")).content.decode()


def test_menu_et_roles_traduits(client, admin_plateforme):
    from apps.accounts.tests.factories import MOT_DE_PASSE
    client.login(username=admin_plateforme.email, password=MOT_DE_PASSE)
    client.post(reverse("set_language"), {"language": "ar", "next": "/"})
    page = client.get(reverse("dashboard:accueil")).content.decode()
    assert "لوحة القيادة" in page and "سجل التدقيق" in page and "الإدارة" in page


def test_langue_externe_ignoree(client):
    client.post(reverse("set_language"), {"language": "de", "next": "/"})
    assert 'lang="fr"' in client.get(reverse("login")).content.decode()


def test_redirection_externe_refusee(client):
    r = client.post(reverse("set_language"), {"language": "ar", "next": "https://evil.example/"})
    assert r.url == "/"


def test_bouton_retour_present_et_traduit(client):
    assert 'id="btn-retour"' in client.get(reverse("login")).content.decode()
    client.post(reverse("set_language"), {"language": "ar", "next": "/"})
    assert "رجوع" in client.get(reverse("login")).content.decode()


def test_fil_d_ariane_rattache_les_pages_de_detail_a_leur_menu():
    from apps.core.navigation import ADMINISTRATION, GENERAL, page_active

    menu = [("", GENERAL), ("Administration", ADMINISTRATION)]
    utilisateurs = reverse("accounts:utilisateurs")
    for chemin in (utilisateurs, f"{utilisateurs}12/"):
        page = page_active(menu, chemin)
        assert (page["section"], page["libelle"], page["lien"]) == ("Administration", "Utilisateurs", utilisateurs)
    assert page_active(menu, "/")["accueil"]
    # L'accueil « / » est le préfixe de tout : il ne doit pas capter les pages sans entrée de menu
    assert page_active(menu, reverse("password_change")) is None


def test_fil_d_ariane_affiche_et_traduit(client, admin_plateforme):
    from apps.accounts.tests.factories import MOT_DE_PASSE
    client.login(username=admin_plateforme.email, password=MOT_DE_PASSE)
    page = client.get(reverse("accounts:utilisateurs")).content.decode()
    fil = page[page.index('aria-label="Vous êtes ici"'):page.index("</nav>", page.index('aria-label="Vous êtes ici"'))]
    assert "Administration" in fil and "Utilisateurs" in fil and 'aria-current="page"' in fil
    client.post(reverse("set_language"), {"language": "ar", "next": "/"})
    assert 'aria-label="أنت هنا"' in client.get(reverse("password_change")).content.decode()
