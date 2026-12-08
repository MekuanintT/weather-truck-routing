"""Security-relevant configuration decisions."""
import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.services.openmeteo import FORECAST_DAYS
from apps.api.serializers import FORECAST_WINDOW_DAYS
from config.settings import parse_debug, resolve_secret_key


@pytest.mark.parametrize("value,expected", [(None, False), ("", False), ("0", False), ("true", False),
                                            ("yes", False), ("1", True)])
def test_debug_is_off_unless_explicitly_enabled(value, expected):
    assert parse_debug(value) is expected


def test_secret_key_is_required_outside_debug():
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        resolve_secret_key("", debug=False)
    assert resolve_secret_key("s3cret", debug=False) == "s3cret"


def test_insecure_development_key_only_exists_in_debug():
    assert resolve_secret_key("", debug=True) == "dev-insecure-key"
    assert resolve_secret_key("real", debug=True) == "real"


def test_project_allowed_hosts_do_not_include_the_test_host():
    """Django's test runner adds "testserver" at runtime; the project's own config must not."""
    import config.settings as project_settings
    assert "testserver" not in project_settings.ALLOWED_HOSTS
    assert project_settings.ALLOWED_HOSTS[:2] == ["localhost", "127.0.0.1"]


def test_forecast_window_always_covers_departure_plus_heatmap():
    """Worst case is late in the UTC day: the forecast starts at 00:00 UTC today, so only
    (days - 1) * 24 hours are guaranteed ahead of "now". The latest allowed departure plus the
    48-hour heatmap (49 stamps, the last hour evaluated at its midpoint) must fit inside that."""
    needed_hours = FORECAST_WINDOW_DAYS * 24 + 49
    guaranteed_hours = (FORECAST_DAYS - 1) * 24
    assert needed_hours <= guaranteed_hours
