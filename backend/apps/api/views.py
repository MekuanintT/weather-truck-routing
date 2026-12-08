from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.domain.ranking import RANKING_CRITERIA
from apps.domain.risk import describe_rules
from apps.services.analyzer import analyze_trip, get_services
from apps.services.heatmap import build_heatmap
from .serializers import AnalyzeRequestSerializer, HeatmapRequestSerializer


class HealthView(APIView):
    throttle_classes = []

    def get(self, request):
        return Response({"status": "ok"})


class RulesView(APIView):
    """The risk rules as data, generated from the same constants the code uses."""
    def get(self, request):
        return Response({**describe_rules(), "ranking": RANKING_CRITERIA})


class GeocodeView(APIView):
    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if not 2 <= len(q) <= 200:
            return Response({"error": "Query 'q' must be between 2 and 200 characters."},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"results": get_services().directions.geocode(q)})


class AnalyzeView(APIView):
    def post(self, request):
        s = AnalyzeRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        result = analyze_trip(
            origin=d["origin"], destination=d["destination"],
            departure=d["departure_time"], weight_lb=d["load_weight"],
            interval_mi=d["checkpoint_interval"], services=get_services())
        return Response(result)


class HeatmapView(APIView):
    def post(self, request):
        s = HeatmapRequestSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        points = [(p["lat"], p["lon"]) for p in d["points"]]
        return Response(build_heatmap(points, d["departure_time"], d["load_weight"],
                                      get_services().weather))
