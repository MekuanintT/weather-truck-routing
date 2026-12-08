"""Framework-free errors raised by the service layer."""


class ServiceError(Exception):
    pass


class UpstreamError(ServiceError):
    """A third-party API failed or returned something unusable (-> HTTP 502)."""


class NoRouteError(ServiceError):
    """No drivable route exists between the points (-> HTTP 422)."""


class ConfigError(ServiceError):
    """Server is missing required configuration (-> HTTP 503)."""


class PlaceNotFoundError(ServiceError):
    """A place name could not be geocoded (-> HTTP 422)."""


class InvalidTripError(ServiceError):
    """The resolved trip is not usable, e.g. start and end coincide (-> HTTP 400)."""
