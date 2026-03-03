from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ActiveUserJWTScheme(OpenApiAuthenticationExtension):
    """Tells the API docs that our own JWT class is an ordinary bearer token."""
    target_class = 'accounts.auth.ActiveUserJWTAuthentication'
    name = 'jwtAuth'

    def get_security_definition(self, auto_schema):
        return {'type': 'http', 'scheme': 'bearer', 'bearerFormat': 'JWT'}
