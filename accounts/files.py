from django.core.files.uploadhandler import FileUploadHandler, SkipFile
from django.http import Http404
from django.utils._os import safe_join
from django.views.static import serve
from django.conf import settings

# Pictures every visitor may see. Everything else is an ID card or a certificate.
PUBLIC_FOLDERS = (
    'patients/profile/', 'doctors/profile/', 'nurses/profile/',
    'pharmacists/profile/', 'donors/profile/', 'medicines/',
)


class SkipUploads(FileUploadHandler):
    """For the public demo: ignore every file, so strangers cannot publish pictures on it."""

    def new_file(self, *args, **kwargs):
        raise SkipFile

    def receive_data_chunk(self, raw_data, start):
        return None

    def file_complete(self, file_size):
        return None


def media_file(request, path):
    """Serve an uploaded file. Identity documents are for the site admins only."""
    # Resolve "..", "//" and similar tricks before looking at the folder.
    full_path = safe_join(settings.MEDIA_ROOT, path)
    path = str(full_path)[len(str(settings.MEDIA_ROOT)):].replace('\\', '/').lstrip('/')

    if not path.lower().startswith(PUBLIC_FOLDERS) and not request.user.is_staff:
        raise Http404
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    response['X-Content-Type-Options'] = 'nosniff'
    return response
