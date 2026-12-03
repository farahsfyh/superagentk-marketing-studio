"""Render a supplied public website as a crisp QR, without fetching it."""
from urllib.parse import urlsplit

from .plan import require


def website_url(value):
    require(isinstance(value, str) and len(value) <= 200 and not any(c.isspace() or ord(c) < 32 for c in value),
            'Use a public website for the Showcase QR code.')
    candidate = value if '://' in value else 'https://' + value
    require(':' not in value or '://' in value, 'Use an HTTP or HTTPS website for the Showcase QR code.')
    parsed = urlsplit(candidate)
    require(parsed.scheme in ('https', 'http') and parsed.hostname and not parsed.username and not parsed.password,
            'Use an HTTP or HTTPS website for the Showcase QR code.')
    return candidate


def qr_image(value, maximum):
    try:
        import qrcode
    except ImportError:
        raise ValueError('Install the editor requirements to render the Showcase website QR.') from None
    qr = qrcode.QRCode(version=None, box_size=1, border=4,
                       error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(website_url(value))
    qr.make(fit=True)
    modules = qr.modules_count + 8
    require(maximum >= modules, 'The selected QR preview is too small for this website.')
    qr.box_size = max(1, maximum // modules)
    return qr.make_image(fill_color='black', back_color='white').convert('RGBA')
