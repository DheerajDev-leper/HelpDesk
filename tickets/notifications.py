import logging
import smtplib

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse

logger = logging.getLogger(__name__)


def send_notification_email(request, recipient, ticket, subject, email_body):
    if not recipient.email:
        logger.warning(
            "Could not send notification email for ticket %s: user %s has no email address",
            ticket.pk,
            recipient.get_username(),
        )
        return

    ticket_url = request.build_absolute_uri(reverse("ticket_detail", args=[ticket.pk]))
    try:
        sent = send_mail(
            subject,
            f"{email_body}\n\nView ticket: {ticket_url}",
            settings.DEFAULT_FROM_EMAIL,
            [recipient.email],
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException) as exc:
        logger.warning("Could not send notification email for ticket %s: %s", ticket.pk, exc)
        return

    if sent != 1:
        logger.warning("Could not send notification email for ticket %s", ticket.pk)
