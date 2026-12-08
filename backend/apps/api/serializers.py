from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.domain.geometry import haversine_mi

ALLOWED_INTERVALS = (10, 25, 50)
MAX_WEIGHT_LB = 150_000
MAX_HEATMAP_POINTS = 400
FORECAST_WINDOW_DAYS = 5     # departure + 48h heatmap must fit in the 7-day forecast


class LatLonSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class PlaceField(serializers.Field):
    """A place name ("Addis Ababa, Ethiopia") or coordinates ({"lat": .., "lon": ..}).

    Names are geocoded by the backend; coordinates are used as given.
    Internal value: a str, or a (lat, lon) tuple.
    """
    default_error_messages = {"invalid": "Enter a place name or an object with lat and lon."}

    def to_internal_value(self, data):
        if isinstance(data, str):
            text = data.strip()
            if not 2 <= len(text) <= 200:
                self.fail("invalid")
            return text
        if isinstance(data, dict):
            s = LatLonSerializer(data=data)
            if not s.is_valid():
                raise serializers.ValidationError(s.errors)
            return (s.validated_data["lat"], s.validated_data["lon"])
        self.fail("invalid")

    def to_representation(self, value):
        return value


def _validate_departure(value):
    now = timezone.now()
    if value < now - timedelta(hours=1):
        raise serializers.ValidationError("Departure cannot be in the past.")
    if value > now + timedelta(days=FORECAST_WINDOW_DAYS):
        raise serializers.ValidationError(
            f"Departure must be within {FORECAST_WINDOW_DAYS} days (weather forecast window).")
    return value


class AnalyzeRequestSerializer(serializers.Serializer):
    origin = PlaceField()
    destination = PlaceField()
    departure_time = serializers.DateTimeField()      # naive values are read as UTC
    load_weight = serializers.FloatField(min_value=1, max_value=MAX_WEIGHT_LB)   # pounds
    checkpoint_interval = serializers.ChoiceField(choices=ALLOWED_INTERVALS, default=25)  # miles

    def validate_departure_time(self, value):
        return _validate_departure(value)

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if isinstance(o, tuple) and isinstance(d, tuple) and haversine_mi(o, d) < 1.0:
            raise serializers.ValidationError("Origin and destination are too close together.")
        return attrs


class HeatmapRequestSerializer(serializers.Serializer):
    points = LatLonSerializer(many=True, allow_empty=False, max_length=MAX_HEATMAP_POINTS)
    departure_time = serializers.DateTimeField()
    load_weight = serializers.FloatField(min_value=1, max_value=MAX_WEIGHT_LB)

    def validate_departure_time(self, value):
        return _validate_departure(value)
