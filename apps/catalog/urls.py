from django.urls import path
from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.book_list_view, name="book_list"),
    path("new/", views.book_create_view, name="book_create"),
    path("wishlist/", views.wishlist_view, name="wishlist"),
    path("manage/", views.taxonomy_manage_view, name="taxonomy_manage"),
    path("copies/<int:pk>/delete/", views.copy_delete_view, name="copy_delete"),
    path("<slug:slug>/", views.book_detail_view, name="book_detail"),
    path("<slug:slug>/edit/", views.book_edit_view, name="book_edit"),
    path("<slug:slug>/delete/", views.book_delete_view, name="book_delete"),
    path("<slug:slug>/copies/", views.copy_manage_view, name="copy_manage"),
    path("<slug:slug>/review/", views.review_submit_view, name="review_submit"),
    path("<slug:slug>/wishlist/", views.wishlist_toggle_view, name="wishlist_toggle"),
]
