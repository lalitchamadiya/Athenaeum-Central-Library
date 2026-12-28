from django.urls import path
from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile_view, name="profile"),
    path("password/", views.password_change_view, name="password_change"),
    path("card/", views.member_card_view, name="my_card"),
    path("members/", views.member_list_view, name="member_list"),
    path("members/new/", views.member_create_view, name="member_create"),
    path("members/<int:pk>/", views.member_detail_view, name="member_detail"),
    path("members/<int:pk>/edit/", views.member_edit_view, name="member_edit"),
    path("members/<int:pk>/card/", views.member_card_view, name="member_card"),
    path("members/<int:pk>/toggle-status/", views.member_toggle_status_view, name="member_toggle_status"),
    path("members/<int:pk>/renew/", views.member_renew_membership_view, name="member_renew"),
]
