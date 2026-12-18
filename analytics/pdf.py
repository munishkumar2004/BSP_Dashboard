import logging
from io import BytesIO

from django.template.loader import render_to_string
from xhtml2pdf import pisa

logger = logging.getLogger(__name__)


def generate_pdf(context):
    """Render core/pdf_template.html into PDF bytes, or return None on failure."""
    try:
        html_string = render_to_string('core/pdf_template.html', context)
        result = BytesIO()

        pdf = pisa.pisaDocument(
            BytesIO(html_string.encode('utf-8')),
            result,
            encoding='utf-8',
        )

        if pdf is not None and not pdf.err:
            return result.getvalue()

        logger.error(
            "PDF generation failed with %s error(s)",
            getattr(pdf, 'err', 'unknown'),
        )
        return None
    except Exception:
        logger.exception("PDF generation raised an exception")
        return None