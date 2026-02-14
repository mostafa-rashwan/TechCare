"""Rules for what people type and upload. Used by the models, so web and API share them."""
import re

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

username_rule = RegexValidator(
    r'^[a-z][a-z0-9_.]{2,19}\Z',
    'Use 3 to 20 lowercase letters, numbers, dots or underscores, starting with a letter.',
)
name_rule = RegexValidator(
    r"^[^\W\d_]+(?:[ '-][^\W\d_]+)*\Z",
    'Use letters only. A space, a hyphen or an apostrophe between names is fine.',
)
phone_rule = RegexValidator(r'^01[0125][0-9]{8}\Z', 'Enter an Egyptian mobile number, such as 01012345678.')

PASSWORD_RULE = (
    'Use at least 8 characters with an uppercase letter, a lowercase letter, a number and a symbol.'
)


def password_rule(password):
    needed = (r'.{8}', r'[a-z]', r'[A-Z]', r'\d', r'[^A-Za-z0-9\s]')
    if not all(re.search(pattern, password) for pattern in needed):
        raise ValidationError(PASSWORD_RULE)


MAX_UPLOAD = 5 * 1024 * 1024
FILE_STARTS = (b'%PDF-', b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n')


def upload_size_rule(file):
    if file.size > MAX_UPLOAD:
        raise ValidationError('This file is too large. The limit is 5 MB.')


def document_rule(file):
    """Accept PDF, JPG and PNG, judged by the content and not only by the name."""
    upload_size_rule(file)
    file.seek(0)
    start = file.read(8)
    file.seek(0)
    allowed_name = file.name.lower().endswith(('.pdf', '.jpg', '.jpeg', '.png'))
    if not allowed_name or not start.startswith(FILE_STARTS):
        raise ValidationError('Upload a PDF, JPG or PNG file.')
