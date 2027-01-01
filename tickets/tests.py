from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from .models import Attachment, Comment, Department, Ticket


class AccessTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner")
        self.other = User.objects.create_user("other")
        self.ticket = Ticket.objects.create(title="VPN", description="Down", created_by=self.owner)

    def test_other_users_cannot_view(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("ticket_detail", args=[self.ticket.pk])).status_code, 404)

    def test_ticket_link_requires_login(self):
        ticket_url = reverse("ticket_detail", args=[self.ticket.pk])
        response = self.client.get(ticket_url)

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={ticket_url}",
            fetch_redirect_response=False,
        )

    def test_requester_cannot_manage(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(reverse("ticket_manage", args=[self.ticket.pk])).status_code, 403)

    def test_each_role_gets_its_own_dashboard(self):
        self.client.force_login(self.owner)
        self.assertTemplateUsed(self.client.get(reverse("dashboard")), "tickets/dashboard_customer.html")
        self.other.is_staff = True
        self.other.save()
        self.client.force_login(self.other)
        self.assertTemplateUsed(self.client.get(reverse("dashboard")), "tickets/dashboard_admin.html")


class DashboardAnalyticsTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.owner = User.objects.create_user("owner")
        self.ticket = Ticket.objects.create(
            title="Printer",
            description="Offline",
            priority=Ticket.Priority.HIGH,
            created_by=self.owner,
            assigned_to=self.staff,
        )

    def test_resolution_timestamp_and_average_are_reported(self):
        self.ticket.status = Ticket.Status.RESOLVED
        self.ticket.save()

        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard"))

        self.assertContains(response, "Average resolution time")
        self.assertContains(response, "resolved or closed ticket")
        self.assertEqual(response.context["resolved_count"], 1)
        self.assertEqual(len(response.context["daily_trends"]), 14)
        self.assertEqual(len(response.context["weekly_trends"]), 8)

    def test_priority_and_staff_metrics_are_reported(self):
        self.ticket.status = Ticket.Status.CLOSED
        self.ticket.save()

        self.client.force_login(self.staff)
        response = self.client.get(reverse("dashboard"))
        team_member = next(member for member in response.context["team"] if member["username"] == "staff")

        self.assertEqual(response.context["priority_stats"][2][2], 1)
        self.assertEqual(team_member["resolved"], 1)


class ActivityHistoryTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.owner = User.objects.create_user("owner")
        self.ticket = Ticket.objects.create(title="VPN", description="Down", created_by=self.owner)

    def test_internal_note_is_hidden_from_customer(self):
        Comment.objects.create(
            ticket=self.ticket,
            author=self.staff,
            body="Investigate the network",
            is_internal=True,
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse("ticket_detail", args=[self.ticket.pk]))
        self.assertNotContains(response, "Investigate the network")

        self.client.force_login(self.staff)
        response = self.client.get(reverse("ticket_detail", args=[self.ticket.pk]))
        self.assertContains(response, "Investigate the network")
        self.assertContains(response, "Internal note")

    def test_staff_assignment_and_status_changes_create_history(self):
        self.ticket.assigned_to = None
        self.client.force_login(self.staff)
        response = self.client.post(reverse("ticket_manage", args=[self.ticket.pk]), {
            "status": Ticket.Status.IN_PROGRESS,
            "priority": Ticket.Priority.HIGH,
            "assigned_to": self.staff.pk,
        })

        self.assertEqual(response.status_code, 302)
        history = self.ticket.comments.filter(is_update=True)
        self.assertTrue(history.filter(body__contains="Status changed").exists())
        self.assertTrue(history.filter(body__contains="Assignment changed").exists())
        self.assertTrue(history.filter(author=self.staff).exists())


class AttachmentTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.owner = User.objects.create_user("owner")
        self.other = User.objects.create_user("other")
        self.ticket = Ticket.objects.create(title="Printer", description="Offline", created_by=self.owner)

    def test_customer_can_attach_file_to_reply(self):
        upload = SimpleUploadedFile("screenshot.png", b"image-data", content_type="image/png")
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("ticket_detail", args=[self.ticket.pk]),
            {"body": "See attached", "files": upload},
        )
        self.assertEqual(response.status_code, 302)
        attachment = Attachment.objects.get()
        self.assertEqual(attachment.original_name, "screenshot.png")
        self.assertEqual(attachment.ticket, self.ticket)

        download = self.client.get(reverse("attachment_download", args=[attachment.pk]))
        self.assertEqual(download.status_code, 200)

    def test_unsupported_file_is_rejected(self):
        upload = SimpleUploadedFile("malware.exe", b"bad", content_type="application/octet-stream")
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("ticket_detail", args=[self.ticket.pk]),
            {"body": "Bad attachment", "files": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "unsupported file type")
        self.assertFalse(Attachment.objects.exists())

    def test_attachment_download_requires_ticket_access(self):
        upload = SimpleUploadedFile("report.pdf", b"pdf-data", content_type="application/pdf")
        attachment = Attachment.objects.create(
            ticket=self.ticket,
            uploaded_by=self.owner,
            file=upload,
            original_name="report.pdf",
            content_type="application/pdf",
            size=upload.size,
        )
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(reverse("attachment_download", args=[attachment.pk])).status_code,
            404,
        )

    def test_internal_comment_attachment_is_staff_only(self):
        comment = Comment.objects.create(
            ticket=self.ticket,
            author=self.staff,
            body="Private",
            is_internal=True,
        )
        upload = SimpleUploadedFile("internal.txt", b"private", content_type="text/plain")
        attachment = Attachment.objects.create(
            ticket=self.ticket,
            comment=comment,
            uploaded_by=self.staff,
            file=upload,
            original_name="internal.txt",
            content_type="text/plain",
            size=upload.size,
        )
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get(reverse("attachment_download", args=[attachment.pk])).status_code,
            403,
        )


class SmartAssignmentTests(TestCase):
    def setUp(self):
        self.staff_a = User.objects.create_user("agent-a", is_staff=True)
        self.staff_b = User.objects.create_user("agent-b", is_staff=True)
        self.owner = User.objects.create_user("owner")
        self.department = Department.objects.create(name="Network")
        self.department.staff_members.add(self.staff_a, self.staff_b)

    def test_department_auto_assignment_uses_lowest_workload(self):
        Ticket.objects.create(
            title="Busy",
            description="Busy ticket",
            created_by=self.owner,
            department=self.department,
            assigned_to=self.staff_a,
        )
        ticket = Ticket.objects.create(
            title="Printer",
            description="Offline",
            created_by=self.owner,
            department=self.department,
        )
        from .views import auto_assign_ticket

        agent = auto_assign_ticket(ticket)
        self.assertEqual(agent, self.staff_b)

    def test_manual_reassignment_requires_reason(self):
        ticket = Ticket.objects.create(
            title="VPN",
            description="Down",
            created_by=self.owner,
            department=self.department,
            assigned_to=self.staff_a,
        )
        self.client.force_login(self.staff_b)
        response = self.client.post(reverse("ticket_manage", args=[ticket.pk]), {
            "status": Ticket.Status.OPEN,
            "priority": Ticket.Priority.MEDIUM,
            "department": self.department.pk,
            "assigned_to": self.staff_b.pk,
        })
        self.assertEqual(response.status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_to, self.staff_a)

    def test_manual_reassignment_reason_is_recorded(self):
        ticket = Ticket.objects.create(
            title="VPN",
            description="Down",
            created_by=self.owner,
            department=self.department,
            assigned_to=self.staff_a,
        )
        self.client.force_login(self.staff_b)
        self.client.post(reverse("ticket_manage", args=[ticket.pk]), {
            "status": Ticket.Status.OPEN,
            "priority": Ticket.Priority.MEDIUM,
            "department": self.department.pk,
            "assigned_to": self.staff_b.pk,
            "reassignment_reason": "Agent-a is unavailable",
        })
        ticket.refresh_from_db()
        self.assertEqual(ticket.assigned_to, self.staff_b)
        history = ticket.comments.filter(is_update=True)
        self.assertTrue(history.filter(body__contains="Agent-a is unavailable").exists())


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EmailNotificationTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.agent = User.objects.create_user("agent", email="agent@example.com", is_staff=True)
        self.owner = User.objects.create_user("owner", email="owner@example.com")
        self.ticket = Ticket.objects.create(title="VPN", description="Down", created_by=self.owner)

    def test_assignment_emails_agent(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("ticket_manage", args=[self.ticket.pk]), {
            "status": Ticket.Status.OPEN,
            "priority": Ticket.Priority.MEDIUM,
            "assigned_to": self.agent.pk,
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["agent@example.com"])
        self.assertIn(f"#{self.ticket.pk}", mail.outbox[0].subject)
        ticket_url = reverse("ticket_detail", args=[self.ticket.pk])
        self.assertIn(ticket_url, mail.outbox[0].body)
        self.client.logout()
        self.assertEqual(self.client.get(ticket_url).status_code, 302)

    def test_public_staff_reply_emails_customer_but_internal_note_does_not(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("ticket_detail", args=[self.ticket.pk]), {
            "body": "We are looking into this.",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["owner@example.com"])

        self.client.post(reverse("ticket_detail", args=[self.ticket.pk]), {
            "body": "Investigate the network privately.",
            "is_internal": "on",
        })
        self.assertEqual(len(mail.outbox), 1)

    def test_notification_centre_is_removed(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/notifications/").status_code, 404)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Notifications")
