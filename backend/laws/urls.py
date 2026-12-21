from django.urls import path

from . import views

urlpatterns = [
    path("laws/", views.law_search, name="law-search"),
    path("laws/labor-standards/", views.labor_standards, name="labor-standards"),
]
