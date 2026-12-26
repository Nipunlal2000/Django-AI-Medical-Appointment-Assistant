from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from .models import DoctorAvailability, DoctorAvailabilitySlot


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("second,expected", [("09:30", [201, 400]), ("10:00", [201, 201])])
def test_parallel_schedule_creation(doctor, second, expected):
    # Each worker opens its own connection before either request starts.
    start = Barrier(2)
    day = timezone.localdate() + timedelta(days=1)

    def schedule(times):
        try:
            client = APIClient()
            client.force_authenticate(doctor.user)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                backend = cursor.fetchone()[0]
            start.wait(timeout=10)
            response = client.post("/api/availability/", {
                "doctor": doctor.pk, "date": day, "start_time": times[0],
                "end_time": times[1], "slot_duration": 30,
            })
            return backend, response.status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(schedule, [("09:00", "10:00"), (second, "11:00")]))
    assert len({backend for backend, _ in results}) == 2
    assert sorted(status for _, status in results) == expected
    assert DoctorAvailability.objects.count() == expected.count(201)
    expected_slots = set()
    for schedule in DoctorAvailability.objects.all():
        current = datetime.combine(day, schedule.start_time)
        while current < datetime.combine(day, schedule.end_time):
            expected_slots.add(current.time())
            current += timedelta(minutes=30)
    slots = list(DoctorAvailabilitySlot.objects.values_list("start_time", flat=True))
    assert sorted(slots) == sorted(expected_slots)
