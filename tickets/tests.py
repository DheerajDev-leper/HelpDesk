from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from .models import Ticket


class AccessTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user("owner")
        self.other = User.objects.create_user("other")
        self.ticket = Ticket.objects.create(title="VPN", description="Down", created_by=self.owner)

    def test_other_users_cannot_view(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("ticket_detail", args=[self.ticket.pk])).status_code, 404)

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
