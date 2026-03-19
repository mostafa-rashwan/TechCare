from django import template
from django.templatetags.static import static

register = template.Library()

# A doctor's card shows the kind of visit, not the doctor. Other specialties get the general check-up photo.
SPECIALTY_PHOTOS = {
    'pediatrics': 'children', 'pediatric_surgery': 'children',
    'orthopedic_surgery': 'joints', 'rheumatology': 'joints', 'sports_medicine': 'joints',
    'geriatrics': 'elderly',
}


@register.filter
def visit_photo(provider):
    """The address of a photo that fits what this doctor or nurse does."""
    if provider.user.role == 'nurse':
        names = ' '.join(service.name.lower() for service in provider.nurse_services.all())
        photo = 'dressing' if 'dressing' in names or 'wound' in names else 'elderly'
    else:
        photo = SPECIALTY_PHOTOS.get(provider.specification, 'checkup')
    return static(f'img/photos/{photo}.webp')
