from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("me/", views.me, name="me"),
    path("signup/", views.signup, name="signup"),
    path("jams/<slug:slug>/", views.jam_detail, name="jam"),
    path("jams/<slug:slug>/submit/", views.entry_edit, name="entry-edit"),
    path("jams/<slug:slug>/entries/<int:pk>/", views.entry_detail, name="entry"),
    path("jams/<slug:slug>/entries/<int:pk>/rate/", views.rate, name="rate"),
    path("jams/<slug:slug>/entries/<int:pk>/comment/", views.comment, name="comment"),
]
