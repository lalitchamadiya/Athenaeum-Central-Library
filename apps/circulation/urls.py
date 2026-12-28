from django.urls import path
from . import views

app_name = "circulation"

urlpatterns = [
    path("loans/", views.loan_list_view, name="loan_list"),
    path("loans/issue/", views.loan_issue_view, name="loan_issue"),
    path("loans/<int:pk>/return/", views.loan_return_view, name="loan_return"),
    path("loans/<int:pk>/renew/", views.loan_renew_view, name="loan_renew"),
    path("reservations/", views.reservation_list_view, name="reservation_list"),
    path("reservations/book/<slug:slug>/", views.reservation_create_view, name="reservation_create"),
    path("reservations/<int:pk>/cancel/", views.reservation_cancel_view, name="reservation_cancel"),
    path("fines/", views.fine_list_view, name="fine_list"),
    path("fines/new/", views.fine_create_view, name="fine_create"),
    path("fines/<int:pk>/pay/", views.fine_pay_view, name="fine_pay"),
    path("fines/<int:pk>/waive/", views.fine_waive_view, name="fine_waive"),
    path("fines/<int:pk>/receipt/", views.fine_receipt_pdf_view, name="fine_receipt"),
    path("notifications/", views.notification_list_view, name="notifications"),
    path("notifications/read-all/", views.notification_mark_all_read_view, name="notifications_read_all"),
    path("notifications/<int:pk>/read/", views.notification_mark_read_view, name="notification_read"),
]
