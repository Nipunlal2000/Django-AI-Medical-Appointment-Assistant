import logging
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import AppointmentNotification

logger = logging.getLogger(__name__)


def queue_notification(appointment, event):
    if not settings.EMAIL_NOTIFICATIONS_ENABLED:
        return
    notice = AppointmentNotification.objects.create(
        appointment=appointment, event=event, revision=appointment.updated_at,
    )

    def publish():
        try:
            send_appointment_email.delay(notice.pk)
        except Exception:
            # A broker outage must not turn a committed booking into an API failure.
            logger.error("Appointment notification %s pending dispatch", notice.pk)

    transaction.on_commit(publish)


@shared_task(ignore_result=True)
def retry_pending_notifications():
    """Run after broker recovery to redispatch outstanding current revisions."""
    if settings.EMAIL_NOTIFICATIONS_ENABLED:
        outstanding = AppointmentNotification.objects.filter(
            sent_at=None, revision=F("appointment__updated_at"), appointment__patient__user__is_active=True,
        )
        for pk in outstanding.values_list("pk", flat=True).iterator():
            send_appointment_email.delay(pk)


@shared_task(bind=True, ignore_result=True, max_retries=3)
def send_appointment_email(self, notice_id):
    if not settings.EMAIL_NOTIFICATIONS_ENABLED:
        return
    try:
        with transaction.atomic():
            notice = AppointmentNotification.objects.select_for_update(of=("self",)).select_related(
                "appointment__patient__user"
            ).get(pk=notice_id)
            appointment = notice.appointment
            user = appointment.patient.user
            if notice.sent_at or appointment.updated_at != notice.revision or not user.is_active:
                return
            sent = send_mail(
                "Appointment update",
                f"Your appointment has been {notice.event}. Sign in to view the details.",
                settings.DEFAULT_FROM_EMAIL, [user.email],
            )
            if not sent:
                raise SMTPException()
            notice.sent_at = timezone.now()
            notice.save(update_fields=["sent_at"])
    except (SMTPException, OSError):
        raise self.retry(exc=RuntimeError("Email delivery failed"), countdown=30 * 2**self.request.retries) from None
