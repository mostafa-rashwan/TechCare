from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = 'api'

    def ready(self):
        from . import schema  # noqa: F401  (registers itself with the API docs)
