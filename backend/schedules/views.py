from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import ScheduleAssignment
from .serializers import FeasibilityRequestSerializer, ScheduleAssignmentSerializer
from .services import check_request_feasibility


@api_view(["GET"])
def schedule_list(request):
    assignments = ScheduleAssignment.objects.select_related("employee", "shift")
    return Response(ScheduleAssignmentSerializer(assignments, many=True).data)


@api_view(["POST"])
def check_feasibility(request):
    serializer = FeasibilityRequestSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    result = check_request_feasibility(serializer.validated_data)
    return Response(result)
