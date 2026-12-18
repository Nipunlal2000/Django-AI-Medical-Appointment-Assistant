from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from rest_framework.permissions import IsAdminUser
from rest_framework.views import APIView

from .mixins import custom200, custom201, custom400
from .models import BookAppointment, Doctor, DoctorAvailability, DoctorAvailabilitySlot, Patient
from .serializers import (
    BookAppointmentSerializer, DoctorAvailabilitySerializer,
    DoctorAvailabilitySlotSerializer, DoctorSerializer, PatientSerializer,
)


@staff_member_required
def internal_user_count(request):
    """Restrict the legacy diagnostic to an active staff session."""
    count = get_user_model().objects.count()
    return JsonResponse({"count": count})


class DoctorAPIView(APIView):
    
    def get(self, request):
        doctors = Doctor.objects.all()
        serializer = DoctorSerializer(doctors, many=True)
        return custom200("Doctors fetched successfully",serializer.data)
    
    def post(self, request):
        data = request.data
        serializer = DoctorSerializer(data=data)
        if serializer.is_valid():
            doctor = serializer.save()
        else:
            return custom400("Failed to create doctor",serializer.errors)

        return custom201("Doctor created successfully",serializer.data)
    

class PatientAPIView(APIView):
    permission_classes = [IsAdminUser]
    
    def get(self, request):
        patients = Patient.objects.all()
        serializer = PatientSerializer(patients, many=True)
        return custom200("Patients fetched successfully",serializer.data)
    
    def post(self, request):
        data = request.data
        serializer = PatientSerializer(data=data)
        if serializer.is_valid():
            patient = serializer.save()
        else:
            return custom400("Failed to create patient",serializer.errors)

        return custom201("Patient created successfully",serializer.data)
    

class BookAppointmentAPIView(APIView):
    permission_classes = [IsAdminUser]
    
    def get(self, request):
        appointments = BookAppointment.objects.all()
        serializer = BookAppointmentSerializer(appointments, many=True)
        return custom200("Appointments fetched successfully",serializer.data)
    
    def post(self, request):
        data = request.data
        serializer = BookAppointmentSerializer(data=data)
        if serializer.is_valid():
            appointment = serializer.save()
        else:
            return custom400("Failed to create appointment",serializer.errors)

        return custom201("Appointment created successfully",serializer.data)

class DoctorAvailabilityAPIView(APIView):
    
    def get(self, request):
        availabilities = DoctorAvailability.objects.all()
        serializer = DoctorAvailabilitySerializer(availabilities, many=True)
        return custom200("Availabilities fetched successfully",serializer.data)
    
    def post(self, request):
        data = request.data
        serializer = DoctorAvailabilitySerializer(data=data)
        if serializer.is_valid():
            availability = serializer.save()
        else:
            return custom400("Failed to create availability",serializer.errors)

        return custom201("Availability created successfully",serializer.data)
    
class AvailabilitySlotAPIView(APIView):
    
    def get(self, request):
        slots = DoctorAvailabilitySlot.objects.all()
        serializer = DoctorAvailabilitySlotSerializer(slots, many=True)
        return custom200("Slots fetched successfully",serializer.data)
    
    def post(self, request):
        data = request.data
        serializer = DoctorAvailabilitySlotSerializer(data=data)
        if serializer.is_valid():
            slot = serializer.save()
        else:
            return custom400("Failed to create slot",serializer.errors)

        return custom201("Slot created successfully",serializer.data)
