import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db  # the pages affichent l'year universitaire (parameter en database)


def test_accueil_repond(client):
    response = client.get(reverse("dashboard:accueil"))
    assert response.status_code == 200
    assert "PFE-Connect" in response.content.decode()


def test_page_connexion_repond(client):
    response = client.get(reverse("login"))
    assert response.status_code == 200


def test_page_404_personnalisee(client, settings):
    settings.DEBUG = False
    response = client.get("/page-inexistante/")
    assert response.status_code == 404
    assert "Page introuvable" in response.content.decode()
