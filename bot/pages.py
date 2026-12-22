"""الصور قبل ما تروح للذكاء: حجم معقول، وصفحات الـ PDF كصور."""

import io
import threading

import pypdfium2
from PIL import Image

from bot.reader import BadFile

SIDE = 1600  # أطول ضلع: الكتابة تبقى واضحة، والحصة ما تنصرف عالفارغ

_one_at_a_time = threading.Lock()  # مكتبة الـ PDF ما تتحمل ملفين سوا


def _jpeg(image: Image.Image) -> bytes:
    image.thumbnail((SIDE, SIDE))
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=85)
    return out.getvalue()


def shrink(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as image:
            return _jpeg(image)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        raise BadFile("الصورة ما تنفتح. دزها مرة ثانية.") from error


def of_pdf(data: bytes, limit: int) -> tuple[list[bytes], int]:
    """(صور أول الصفحات، عدد الصفحات كلها)."""
    with _one_at_a_time:
        try:
            document = pypdfium2.PdfDocument(data)
            try:
                shots = []
                for number in range(min(len(document), limit)):
                    page = document[number]
                    shots.append(_jpeg(page.render(scale=SIDE / max(page.get_size())).to_pil()))
                return shots, len(document)
            finally:
                document.close()
        except (pypdfium2.PdfiumError, ValueError, ZeroDivisionError) as error:
            raise BadFile("ملف الـ PDF ما ينفتح (يمكن بي كلمة سر). صوّر الصفحات ودزها.") from error
