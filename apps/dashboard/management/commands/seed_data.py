import textwrap
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from apps.accounts.models import User
from apps.catalog.models import Author, Book, BookCopy, BookReview, Category, Publisher, ShelfLocation, Wishlist
from apps.circulation.models import Fine, Loan, Notification, Reservation
from apps.dashboard.models import AuditLog, LibrarySetting


def _load_font(size: int, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/georgiab.ttf" if bold else "C:/Windows/Fonts/georgia.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hex_to_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def generate_book_cover(title: str, author: str, category: str, color_hex: str) -> ContentFile:
    w, h = 420, 630
    base = _hex_to_rgb(color_hex)
    darker = tuple(max(c - 32, 0) for c in base)
    lighter = tuple(min(c + 26, 255) for c in base)

    img = Image.new("RGB", (w, h), base)
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(h):
        t = y / h
        r = int(lighter[0] * (1 - t) + darker[0] * t)
        g = int(lighter[1] * (1 - t) + darker[1] * t)
        b = int(lighter[2] * (1 - t) + darker[2] * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Spine shadow on left
    for x in range(18):
        shade = int(45 * (1 - x / 18))
        draw.line([(x, 0), (x, h)], fill=(max(base[0] - shade, 0), max(base[1] - shade, 0), max(base[2] - shade, 0)))

    # Editorial double border
    gold = (232, 206, 152)
    draw.rectangle([34, 30, w - 26, h - 30], outline=gold, width=2)
    draw.rectangle([42, 38, w - 34, h - 38], outline=(255, 255, 255), width=1)

    font_cat = _load_font(15, bold=False)
    font_title = _load_font(34, bold=True)
    font_author = _load_font(20, bold=False)
    font_brand = _load_font(13, bold=True)

    # Category pill text
    draw.text((64, 68), category.upper(), fill=gold, font=font_cat)
    draw.line([(64, 96), (170, 96)], fill=gold, width=2)

    # Title wrapped
    wrapped = textwrap.wrap(title, width=15)[:5]
    y_cursor = 155
    for line in wrapped:
        draw.text((64, y_cursor), line, fill=(255, 255, 255), font=font_title)
        y_cursor += 44

    # Geometric emblem
    cx, cy = w // 2 + 4, h - 190
    draw.ellipse([cx - 32, cy - 32, cx + 32, cy + 32], outline=gold, width=2)
    draw.polygon([(cx, cy - 18), (cx + 16, cy), (cx, cy + 18), (cx - 16, cy)], outline=(255, 255, 255), width=2)

    # Author at bottom
    draw.text((64, h - 120), author, fill=(238, 244, 240), font=font_author)
    draw.text((64, h - 72), "ATHENAEUM PRESS", fill=gold, font=font_brand)

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return ContentFile(buf.getvalue())


class Command(BaseCommand):
    help = "Seed the database with realistic library data and generated book covers (idempotent)."

    def handle(self, *args, **options):
        today = timezone.localdate()

        # 1. Library Settings
        settings_obj = LibrarySetting.get_solo()
        settings_obj.library_name = "Athenaeum Central Library"
        settings_obj.tagline = "Modern Knowledge & Circulation Management"
        settings_obj.fine_per_day = Decimal("1.50")
        settings_obj.grace_period_days = 1
        settings_obj.save()

        # 2. Users
        def upsert_user(username, password, role, first, last, email, tier="STANDARD", dept="", phone=""):
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "role": role,
                    "first_name": first,
                    "last_name": last,
                    "email": email,
                    "membership_tier": tier,
                    "membership_status": User.MembershipStatus.ACTIVE,
                    "membership_expiry": today + timedelta(days=365),
                    "department": dept,
                    "phone": phone,
                    "is_staff": role in {User.Role.ADMIN, User.Role.LIBRARIAN},
                    "is_superuser": role == User.Role.ADMIN,
                },
            )
            if created:
                user.set_password(password)
                user.save()
            return user

        admin = upsert_user("admin", "admin12345", User.Role.ADMIN, "Eleanor", "Vance", "admin@athenaeumlms.org", User.MembershipTier.FACULTY, "Administration", "+1 555-0100")
        librarian = upsert_user("librarian", "lib12345", User.Role.LIBRARIAN, "Marcus", "Sterling", "desk@athenaeumlms.org", User.MembershipTier.FACULTY, "Circulation", "+1 555-0101")
        alice = upsert_user("alice", "member12345", User.Role.MEMBER, "Alice", "Morgan", "alice@example.com", User.MembershipTier.STUDENT, "Computer Science", "+1 555-0201")
        bob = upsert_user("bob", "member12345", User.Role.MEMBER, "Bob", "Patel", "bob@example.com", User.MembershipTier.STANDARD, "Architecture", "+1 555-0202")
        clara = upsert_user("clara", "member12345", User.Role.MEMBER, "Clara", "Chen", "clara@example.com", User.MembershipTier.FACULTY, "Physics", "+1 555-0203")
        david = upsert_user("david", "member12345", User.Role.MEMBER, "David", "Kim", "david@example.com", User.MembershipTier.PREMIUM, "Economics", "+1 555-0204")
        elena = upsert_user("elena", "member12345", User.Role.MEMBER, "Elena", "Rostova", "elena@example.com", User.MembershipTier.STUDENT, "Literature", "+1 555-0205")
        farhan = upsert_user("farhan", "member12345", User.Role.MEMBER, "Farhan", "Qureshi", "farhan@example.com", User.MembershipTier.STANDARD, "History", "+1 555-0206")

        # 3. Categories
        cat_specs = [
            ("Computer Science", "#1B4332", "bi-cpu"),
            ("Literature", "#6B2D38", "bi-feather"),
            ("Science", "#1E4D6B", "bi-atom"),
            ("History", "#7A4B1E", "bi-hourglass-split"),
            ("Philosophy", "#3E2F5B", "bi-compass"),
            ("Design & Arts", "#9A4A3A", "bi-palette"),
            ("Economics", "#2B5B53", "bi-graph-up-arrow"),
            ("Psychology", "#4A4E69", "bi-lightbulb"),
        ]
        categories = {}
        for name, color, icon in cat_specs:
            c, _ = Category.objects.get_or_create(name=name, defaults={"color": color, "icon": icon, "description": f"Curated works in {name}."})
            categories[name] = c

        # 4. Publishers & Shelves
        pub_names = [
            ("O'Reilly Media", "USA"), ("Penguin Classics", "UK"), ("MIT Press", "USA"),
            ("Princeton University Press", "USA"), ("Oxford University Press", "UK"),
            ("HarperCollins", "USA"), ("Farrar, Straus and Giroux", "USA"), ("Addison-Wesley", "USA"),
        ]
        publishers = {n: Publisher.objects.get_or_create(name=n, defaults={"country": c})[0] for n, c in pub_names}

        shelf_specs = [
            ("F1-A01", "Ground Floor", "Aisle A", "Computer Science"),
            ("F1-A02", "Ground Floor", "Aisle B", "Science & Math"),
            ("F2-B01", "First Floor", "Aisle A", "Classic Literature"),
            ("F2-B02", "First Floor", "Aisle B", "History & Philosophy"),
            ("F3-C01", "Second Floor", "Aisle A", "Economics & Policy"),
            ("F3-C02", "Second Floor", "Aisle B", "Design & Psychology"),
        ]
        shelves = {code: ShelfLocation.objects.get_or_create(code=code, defaults={"floor": fl, "aisle": ai, "section": sec})[0] for code, fl, ai, sec in shelf_specs}

        # 5. Books (18 rich curated titles)
        book_specs = [
            ("Designing Data-Intensive Applications", "9781449373320", ["Martin Kleppmann"], "Computer Science", "O'Reilly Media", 2017, 616, "QA76.9.D3", "F1-A01", 3, True, "The foundational guide to reliability, scalability, and maintainability of modern distributed systems."),
            ("Clean Architecture", "9780134494166", ["Robert C. Martin"], "Computer Science", "Addison-Wesley", 2017, 432, "QA76.76.A7", "F1-A01", 2, True, "A craftsman's guide to software structure, boundaries, and long-term architectural discipline."),
            ("Introduction to Algorithms", "9780262046305", ["Thomas H. Cormen", "Charles E. Leiserson"], "Computer Science", "MIT Press", 2022, 1312, "QA76.6.I58", "F1-A01", 3, False, "Comprehensive reference covering classic and modern algorithms, graphs, and complexity analysis."),
            ("The Pragmatic Programmer", "9780135957059", ["David Thomas", "Andrew Hunt"], "Computer Science", "Addison-Wesley", 2019, 352, "QA76.6.H85", "F1-A01", 2, False, "Timeless engineering wisdom from journey to mastery for modern software developers."),
            ("Crime and Punishment", "9780140449136", ["Fyodor Dostoevsky"], "Literature", "Penguin Classics", 2003, 671, "PG3326.C7", "F2-B01", 3, True, "A profound psychological study of guilt, morality, and redemption in 19th-century St. Petersburg."),
            ("Pride and Prejudice", "9780141439518", ["Jane Austen"], "Literature", "Penguin Classics", 2002, 432, "PR4034.P7", "F2-B01", 2, False, "Witty and enduring novel of manners, family ambition, and love in Regency England."),
            ("The Odyssey", "9780140268867", ["Homer"], "Literature", "Penguin Classics", 1996, 541, "PA4025.A5", "F2-B01", 2, False, "The epic ten-year voyage of Odysseus home from Troy, filled with myth and cunning."),
            ("A Brief History of Time", "9780553380163", ["Stephen Hawking"], "Science", "HarperCollins", 1998, 212, "QB981.H37", "F1-A02", 3, True, "Landmark exploration of cosmology, black holes, spacetime, and the origins of the universe."),
            ("The Selfish Gene", "9780198788607", ["Richard Dawkins"], "Science", "Oxford University Press", 2016, 496, "QH437.D38", "F1-A02", 2, False, "A lucid and provocative account of evolution viewed from the perspective of the gene."),
            ("Sapiens", "9780062316097", ["Yuval Noah Harari"], "History", "HarperCollins", 2015, 464, "CB113.H4", "F2-B02", 3, True, "A sweeping narrative tracing humankind from ancient foragers to modern global civilization."),
            ("The Silk Roads", "9781101912379", ["Peter Frankopan"], "History", "Oxford University Press", 2017, 672, "D20.F73", "F2-B02", 2, False, "A new history of the world viewed through the vibrant trade arteries connecting East and West."),
            ("Meditations", "9780140449334", ["Marcus Aurelius"], "Philosophy", "Penguin Classics", 2006, 254, "B580.H39", "F2-B02", 3, False, "Private Stoic reflections on duty, resilience, humility, and inner tranquility."),
            ("The Republic", "9780140455113", ["Plato"], "Philosophy", "Penguin Classics", 2007, 416, "JC71.P35", "F2-B02", 2, False, "Socratic dialogue examining justice, the ideal city-state, and the nature of knowledge."),
            ("The Design of Everyday Things", "9780465050659", ["Don Norman"], "Design & Arts", "HarperCollins", 2013, 368, "TS171.4.N67", "F3-C02", 3, True, "Essential treatise on human-centered design, affordances, signifiers, and usability."),
            ("Grid Systems in Graphic Design", "9783721201451", ["Josef Müller-Brockmann"], "Design & Arts", "Princeton University Press", 1996, 176, "Z246.M83", "F3-C02", 2, False, "The classic manual on typographic proportion, visual rhythm, and structured page layout."),
            ("Capital in the Twenty-First Century", "9780674430006", ["Thomas Piketty"], "Economics", "Princeton University Press", 2014, 696, "HB523.P55", "F3-C01", 2, False, "A landmark empirical analysis of wealth concentration, inequality, and economic growth."),
            ("Freakonomics", "9780060731335", ["Steven D. Levitt"], "Economics", "HarperCollins", 2009, 336, "HB74.P8", "F3-C01", 2, False, "Using economic incentives and data to uncover the hidden side of everyday decisions."),
            ("Thinking, Fast and Slow", "9780374533557", ["Daniel Kahneman"], "Psychology", "Farrar, Straus and Giroux", 2011, 499, "BF441.K238", "F3-C02", 3, False, "Nobel laureate's masterpiece on intuitive vs. analytical thought and cognitive biases."),
        ]

        books = []
        for (title, isbn, auth_list, cat_name, pub_name, year, pages, call_no, shelf_code, n_copies, featured, desc) in book_specs:
            book, created = Book.objects.get_or_create(
                isbn=isbn,
                defaults={
                    "title": title,
                    "category": categories[cat_name],
                    "publisher": publishers[pub_name],
                    "publication_year": year,
                    "pages": pages,
                    "call_number": call_no,
                    "is_featured": featured,
                    "description": desc,
                    "tags": f"{cat_name.lower()}, curated, library pick",
                },
            )
            if created:
                for aname in auth_list:
                    aobj, _ = Author.objects.get_or_create(name=aname)
                    book.authors.add(aobj)
                cover_file = generate_book_cover(title, auth_list[0], cat_name, categories[cat_name].color)
                book.cover_image.save(f"cover_{book.pk}.png", cover_file, save=True)
                for idx in range(n_copies):
                    BookCopy.objects.create(
                        book=book,
                        shelf=shelves[shelf_code],
                        status=BookCopy.Status.AVAILABLE,
                        condition=BookCopy.Condition.NEW if idx == 0 else BookCopy.Condition.GOOD,
                        price=Decimal("32.00") + Decimal(idx * 2),
                    )
            books.append(book)

        # 6. Seed realistic loans, holds, fines, reviews, notifications (only if no loans exist yet)
        if not Loan.objects.exists():
            now = timezone.now()
            sample_copies = list(BookCopy.objects.select_related("book").order_by("id"))

            def make_loan(copy, member, days_ago, due_offset, returned_days_ago=None):
                issued = now - timedelta(days=days_ago)
                due = today + timedelta(days=due_offset)
                status = Loan.Status.ISSUED
                ret_at = None
                if returned_days_ago is not None:
                    status = Loan.Status.RETURNED
                    ret_at = now - timedelta(days=returned_days_ago)
                elif due < today:
                    status = Loan.Status.OVERDUE
                loan = Loan.objects.create(
                    copy=copy, member=member, issued_by=librarian,
                    issued_at=issued, due_date=due, returned_at=ret_at,
                    returned_to=librarian if ret_at else None, status=status,
                    condition_out=copy.condition, condition_in=copy.condition if ret_at else "",
                )
                if status != Loan.Status.RETURNED:
                    copy.status = BookCopy.Status.LOANED
                    copy.save(update_fields=["status"])
                return loan

            # Returned historical loans (for rich chart trend!)
            members_cycle = [alice, bob, clara, david, elena, farhan]
            for i in range(10):
                make_loan(sample_copies[i % len(sample_copies)], members_cycle[i % 6], days_ago=12 - (i % 10), due_offset=2, returned_days_ago=max(1, 7 - (i % 7)))

            # Active loans (on-time & due soon)
            make_loan(sample_copies[0], alice, days_ago=5, due_offset=9)
            make_loan(sample_copies[3], alice, days_ago=12, due_offset=2)
            make_loan(sample_copies[6], bob, days_ago=3, due_offset=11)
            make_loan(sample_copies[9], clara, days_ago=4, due_offset=26)
            make_loan(sample_copies[12], david, days_ago=1, due_offset=29)

            # Overdue loans
            ov1 = make_loan(sample_copies[15], elena, days_ago=24, due_offset=-6)
            ov2 = make_loan(sample_copies[18], farhan, days_ago=20, due_offset=-4)

            # Fines (unpaid + paid)
            Fine.objects.create(
                loan=ov1, member=elena, reason=Fine.Reason.OVERDUE,
                description=f"Overdue return accrual: {ov1.copy.book.title}",
                amount=Decimal("9.00"), status=Fine.Status.UNPAID, handled_by=librarian,
            )
            Fine.objects.create(
                loan=ov2, member=farhan, reason=Fine.Reason.OVERDUE,
                description=f"Overdue return accrual: {ov2.copy.book.title}",
                amount=Decimal("6.00"), status=Fine.Status.UNPAID, handled_by=librarian,
            )
            Fine.objects.create(
                member=bob, reason=Fine.Reason.OVERDUE,
                description="Previous late return settlement",
                amount=Decimal("4.50"), amount_paid=Decimal("4.50"),
                status=Fine.Status.PAID, payment_method=Fine.PaymentMethod.CARD,
                receipt_number=f"RCP-{today:%Y%m}-00001", paid_at=now - timedelta(days=3), handled_by=librarian,
            )

            # Reservations
            Reservation.objects.create(book=books[0], member=bob, status=Reservation.Status.PENDING)
            Reservation.objects.create(book=books[5], member=alice, status=Reservation.Status.PENDING)

            # Wishlists & Reviews
            Wishlist.objects.get_or_create(user=alice, book=books[7])
            Wishlist.objects.get_or_create(user=alice, book=books[13])
            BookReview.objects.get_or_create(book=books[0], user=alice, defaults={"rating": 5, "comment": "Essential reading for backend and systems engineers."})
            BookReview.objects.get_or_create(book=books[4], user=elena, defaults={"rating": 5, "comment": "Unforgettable psychological depth and pacing."})
            BookReview.objects.get_or_create(book=books[9], user=david, defaults={"rating": 4, "comment": "Thought-provoking big-picture historical synthesis."})

            # Notifications
            Notification.objects.create(user=alice, title="Due Soon Reminder", message="One of your borrowed books is due in 2 days.", level=Notification.Level.WARNING, link="/circulation/loans/")
            Notification.objects.create(user=elena, title="Loan Overdue", message="Please return your overdue book to avoid additional late fees.", level=Notification.Level.DANGER, link="/circulation/loans/")
            Notification.objects.create(user=bob, title="Payment Received", message="Your fine payment of $4.50 has been processed.", level=Notification.Level.SUCCESS, link="/circulation/fines/")

            # Audit log samples
            AuditLog.objects.create(actor=admin, action="SYSTEM_INITIALIZED", entity_type="LibrarySetting", entity_id=1, details="Seeded Athenaeum Central Library catalog and policies.")
            AuditLog.objects.create(actor=librarian, action="LOAN_ISSUED", entity_type="Loan", entity_id=ov1.pk, details=f"Issued {ov1.copy.accession_number} to {elena.member_id}")
            AuditLog.objects.create(actor=librarian, action="FINE_PAID", entity_type="Fine", entity_id=3, details="Collected $4.50 via Card from Bob Patel")

        self.stdout.write(self.style.SUCCESS(
            f"Seed complete! Books: {Book.objects.count()} | Copies: {BookCopy.objects.count()} | "
            f"Users: {User.objects.count()} | Loans: {Loan.objects.count()}"
        ))
        self.stdout.write("Demo logins: admin/admin12345 | librarian/lib12345 | alice/member12345")
