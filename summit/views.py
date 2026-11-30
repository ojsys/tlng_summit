import logging
from django.conf import settings
from django.contrib import messages
from django.core.mail import send_mail
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string

from .forms import ConferenceRegistrationForm, NominationForm
from .models import (
    AboutSectionContent, ConferenceRegistration, Edition,
    ExhibitionPackage, GalleryAlbum, GalleryPhoto, Highlight, SiteSettings,
    SponsorshipLevel, SummitOrganizer,
)

logger = logging.getLogger('summit')


def _client_ip(request):
    return request.META.get('REMOTE_ADDR')


def _highlights(edition):
    """Active feature cards for an edition, plus the ones shared by every edition."""
    return Highlight.objects.filter(Q(edition=edition) | Q(edition__isnull=True), is_active=True)


def home(request):
    edition = Edition.get_current()
    highlights = _highlights(edition)
    public_photos = GalleryPhoto.objects.filter(album__is_published=True)
    gallery_photos = list(public_photos.select_related('album')
                          .order_by('-album__year', 'album__order', 'order', 'id')[:7])
    context = {
        'event_content': edition,
        'edition': edition,
        'about_section_content': AboutSectionContent.get_solo(),
        'topics': [h for h in highlights if h.section == 'topics'],
        'why_attend': [h for h in highlights if h.section == 'why_attend'],
        'featured_speakers': edition.speakers.all(),
        'sponsors': edition.sponsors.filter(is_active=True).select_related('level'),
        'summit_organizers': SummitOrganizer.objects.filter(is_active=True),
        'gallery_photos': gallery_photos,
        'gallery_total': public_photos.count() if gallery_photos else 0,
    }
    return render(request, 'summit/home.html', context)


def speakers(request):
    edition = Edition.get_current()
    return render(request, 'summit/speakers.html', {'speakers': edition.speakers.all(), 'edition': edition})


def sponsorship(request):
    context = {
        'sponsorship_levels': SponsorshipLevel.objects.all(),
        'exhibition_packages': ExhibitionPackage.objects.all(),
        'partner_benefits': Highlight.objects.filter(section='partner_benefits', is_active=True),
    }
    return render(request, 'summit/sponsorship.html', context)


def nominations(request):
    categories = Edition.get_current().award_categories.filter(is_active=True)
    if request.method == 'POST':
        form = NominationForm(request.POST, request.FILES)
        if form.is_valid():
            nomination = form.save()
            logger.info('New nomination: %s for %s by %s', nomination.nominee_name,
                        nomination.category.name, nomination.nominator_email)
            return redirect('nomination_success')
        logger.warning('Invalid nomination form from %s: %s', _client_ip(request), form.errors.as_json())
    else:
        form = NominationForm()
    return render(request, 'summit/nominations.html', {'categories': categories, 'form': form})


def nomination_success(request):
    return render(request, 'summit/nomination_success.html')


# ------------------------------------------------------------------ gallery

def _visible_albums(request):
    albums = GalleryAlbum.objects.annotate(photo_count=Count('photos'))
    if not request.user.is_staff:
        albums = albums.filter(is_published=True)
    return albums


def gallery(request):
    albums = [a for a in _visible_albums(request) if a.photo_count or request.user.is_staff]
    photos = (GalleryPhoto.objects.filter(album__in=[a.pk for a in albums])
              .select_related('album')
              .order_by('-album__year', 'album__order', '-album__event_date', 'album_id', 'order', 'id'))
    context = {
        'albums': albums,
        'photos': photos,
        'years': sorted({a.year for a in albums}, reverse=True),
    }
    return render(request, 'summit/gallery.html', context)


def gallery_album(request, slug):
    album = get_object_or_404(_visible_albums(request), slug=slug)
    photos = album.photos.all()
    others = (_visible_albums(request).exclude(pk=album.pk)
              .filter(photo_count__gt=0).prefetch_related('photos')[:3])
    return render(request, 'summit/gallery_album.html',
                  {'album': album, 'photos': photos, 'other_albums': others})


# ----------------------------------------------------------------- editions

def _visible_editions(request):
    editions = Edition.objects.all()
    if not request.user.is_staff:
        editions = editions.filter(is_published=True)
    return editions


def editions(request):
    past = (_visible_editions(request).filter(is_current=False)
            .annotate(speaker_count=Count('speakers', distinct=True),
                      category_count=Count('award_categories', distinct=True)))
    return render(request, 'summit/editions.html', {'editions': past, 'current': Edition.get_current()})


def edition_detail(request, slug):
    edition = get_object_or_404(_visible_editions(request), slug=slug)
    if edition.is_current and not request.GET.get('preview'):
        return redirect('home')
    highlights = _highlights(edition)
    albums = edition.albums.annotate(photo_count=Count('photos')).filter(photo_count__gt=0)
    if not request.user.is_staff:
        albums = albums.filter(is_published=True)
    context = {
        'edition': edition,
        'event_content': edition,
        'speakers': edition.speakers.all(),
        'sponsors': edition.sponsors.filter(is_active=True).select_related('level'),
        'categories': edition.award_categories.filter(is_active=True),
        'topics': [h for h in highlights if h.section == 'topics'],
        'albums': albums,
        'other_editions': _visible_editions(request).filter(is_current=False).exclude(pk=edition.pk)[:6],
    }
    return render(request, 'summit/edition_detail.html', context)


# ------------------------------------------------------------- registration

def _send_registration_emails(request, registration):
    site = SiteSettings.get_solo()
    ctx = {'registration': registration, 'site_settings': site,
           'event_content': registration.edition or Edition.get_current(),
           'site_url': request.build_absolute_uri('/')}
    if site.send_confirmation_emails:
        try:
            send_mail(
                subject=f'Your registration is confirmed: {registration.reference}',
                message=render_to_string('summit/emails/registration_confirmation.txt', ctx),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[registration.email],
            )
        except Exception:
            logger.error('Could not send confirmation email to %s', registration.email, exc_info=True)
    if site.registration_notify_contact:
        try:
            send_mail(
                subject=f'New registration: {registration.full_name} ({registration.ticket})',
                message=render_to_string('summit/emails/registration_notification.txt', ctx),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[site.registration_notify_contact],
            )
        except Exception:
            logger.error('Could not send registration notification', exc_info=True)


def registration(request):
    site = SiteSettings.get_solo()
    edition = Edition.get_current()
    tickets = edition.ticket_types.filter(is_active=True)
    has_tickets = any(not t.is_sold_out for t in tickets)

    if not site.registration_open or not has_tickets:
        return render(request, 'summit/registration.html',
                      {'closed': True, 'sold_out': site.registration_open and not has_tickets})

    if request.method == 'POST':
        form = ConferenceRegistrationForm(request.POST, edition=edition)
        if form.is_valid():
            reg = form.save()
            logger.info('New registration %s: %s (%s) - %s', reg.reference, reg.full_name, reg.email, reg.ticket)
            _send_registration_emails(request, reg)
            request.session['registration_id'] = reg.pk
            return redirect('registration_success')
        logger.warning('Invalid registration form from %s: %s', _client_ip(request), form.errors.as_json())
    else:
        form = ConferenceRegistrationForm(edition=edition)
    return render(request, 'summit/registration.html',
                  {'form': form, 'tickets': tickets, 'event_content': edition})


def registration_success(request):
    reg = None
    reg_id = request.session.get('registration_id')
    if reg_id:
        reg = ConferenceRegistration.objects.select_related('ticket__edition').filter(pk=reg_id).first()
    return render(request, 'summit/registration_success.html',
                  {'registration': reg, 'event_content': (reg and reg.edition) or Edition.get_current()})
