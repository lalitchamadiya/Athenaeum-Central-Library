from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Author, Book, BookCopy, Category, Publisher, ShelfLocation
from apps.circulation.models import Fine, Loan, Reservation
from apps.circulation.services import (
    CirculationError,
    issue_loan,
    place_reservation,
    record_fine_payment,
    renew_loan,
    return_loan,
)
from apps.dashboard.models import LibrarySetting


class LMSSystemTests(TestCase):
    def setUp(self):
        self.settings_obj = LibrarySetting.get_solo()
        self.settings_obj.fine_per_day = Decimal("2.00")
        self.settings_obj.grace_period_days = 0
        self.settings_obj.save()

        self.admin = User.objects.create_superuser(
            username="admin_t", email="admin@t.org", password="password123", role=User.Role.ADMIN
        )
        self.librarian = User.objects.create_user(
            username="lib_t", email="lib@t.org", password="password123", role=User.Role.LIBRARIAN, is_staff=True
        )
        self.member = User.objects.create_user(
            username="mem_t", email="mem@t.org", password="password123", role=User.Role.MEMBER,
            membership_tier=User.MembershipTier.STANDARD,
        )
        self.member2 = User.objects.create_user(
            username="mem2_t", email="mem2@t.org", password="password123", role=User.Role.MEMBER,
            membership_tier=User.MembershipTier.STUDENT,
        )

        self.cat = Category.objects.create(name="Technology")
        self.author = Author.objects.create(name="Jane Doe")
        self.pub = Publisher.objects.create(name="Test Press")
        self.shelf = ShelfLocation.objects.create(code="T1-A1", floor="1", aisle="A", section="Tech")

        self.book = Book.objects.create(
            title="Django Mastery", isbn="9780000000001", category=self.cat, publisher=self.pub, publication_year=2025
        )
        self.book.authors.add(self.author)
        self.copy1 = BookCopy.objects.create(book=self.book, shelf=self.shelf, status=BookCopy.Status.AVAILABLE, price=Decimal("40.00"))
        self.copy2 = BookCopy.objects.create(book=self.book, shelf=self.shelf, status=BookCopy.Status.AVAILABLE, price=Decimal("40.00"))

    def test_member_id_auto_generated(self):
        self.assertTrue(self.member.member_id.startswith("LIB-"))
        self.assertNotEqual(self.member.member_id, self.member2.member_id)

    def test_public_and_auth_views(self):
        for url in [reverse("dashboard:home"), reverse("catalog:book_list"), reverse("accounts:login"), reverse("accounts:register")]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Failed on {url}")

        # Member accessing staff routes gets 403
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("accounts:member_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:settings")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 200)
        self.assertEqual(self.client.get(reverse("accounts:my_card")).status_code, 200)

        # Librarian accesses staff routes but not admin-only routes
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.get(reverse("accounts:member_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:settings")).status_code, 403)

        # Admin accesses everything including exports
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:settings")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:audit_log")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:reports") + "?type=circulation&export=csv").status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:reports") + "?type=inventory&export=xlsx").status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:reports") + "?type=members&export=pdf").status_code, 200)

    def test_issue_renew_return_and_hold_queue(self):
        # Issue copy1 to member
        loan = issue_loan(copy=self.copy1, member=self.member, actor=self.librarian)
        self.copy1.refresh_from_db()
        self.assertEqual(self.copy1.status, BookCopy.Status.LOANED)

        # Double issue fails
        with self.assertRaises(CirculationError):
            issue_loan(copy=self.copy1, member=self.member2, actor=self.librarian)

        # Renew succeeds before any hold
        old_due = loan.due_date
        loan = renew_loan(loan=loan, actor=self.member)
        self.assertGreater(loan.due_date, old_due)
        self.assertEqual(loan.renewals_count, 1)

        # Member2 places a reservation -> blocks further renewal
        res = place_reservation(book=self.book, member=self.member2)
        self.assertEqual(res.status, Reservation.Status.PENDING)
        with self.assertRaises(CirculationError):
            renew_loan(loan=loan, actor=self.member)

        # Return copy1 late -> creates fine & assigns copy to member2's hold
        loan.due_date = timezone.localdate() - timedelta(days=3)
        loan.save()
        loan, fines = return_loan(loan=loan, actor=self.librarian, condition_in=BookCopy.Condition.GOOD)
        self.assertEqual(loan.status, Loan.Status.RETURNED)
        self.assertEqual(len(fines), 1)
        self.assertEqual(fines[0].amount, Decimal("6.00"))

        self.copy1.refresh_from_db()
        res.refresh_from_db()
        self.assertEqual(self.copy1.status, BookCopy.Status.RESERVED)
        self.assertEqual(res.status, Reservation.Status.READY)

        # Pay fine and verify PDF receipt
        fine = record_fine_payment(fine=fines[0], amount=Decimal("6.00"), method=Fine.PaymentMethod.CASH, actor=self.librarian)
        self.assertEqual(fine.status, Fine.Status.PAID)
        self.assertTrue(fine.receipt_number.startswith("RCP-"))

        self.client.force_login(self.member)
        pdf_resp = self.client.get(reverse("circulation:fine_receipt", args=[fine.pk]))
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")

        # Member2 can pick up their reserved copy
        loan2 = issue_loan(copy=self.copy1, member=self.member2, actor=self.librarian)
        res.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.FULFILLED)
        self.assertEqual(loan2.status, Loan.Status.ISSUED)

    def test_wishlist_and_review(self):
        self.client.force_login(self.member)
        resp = self.client.post(reverse("catalog:wishlist_toggle", args=[self.book.slug]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.member.wishlist_items.count(), 1)

        resp = self.client.post(
            reverse("catalog:review_submit", args=[self.book.slug]),
            {"rating": 5, "comment": "Fantastic book!"},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.book.average_rating, 5.0)
