from .models import Edition, SiteSettings


def site_settings(request):
    """Make site settings available globally in templates"""
    return {
        'site_settings': SiteSettings.get_solo(),
        # Callables are only evaluated if a template uses them.
        'has_past_editions': lambda: Edition.past().exists(),
    }
