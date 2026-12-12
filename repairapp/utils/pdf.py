import os
from django.conf import settings

def link_callback(uri, rel):
    """
    แปลง URI (ที่เริ่มจาก STATIC_URL หรือ MEDIA_URL)
    ให้กลายเป็นพาธจริงในเครื่อง เพื่อให้ xhtml2pdf อ่านไฟล์ (เช่น font, css, รูป) ได้
    """
    s_url = settings.STATIC_URL      # เช่น '/static/'
    s_root = settings.STATIC_ROOT    # เช่น BASE_DIR / 'staticfiles'
    m_url = settings.MEDIA_URL       # เช่น '/media/'
    m_root = settings.MEDIA_ROOT     # เช่น BASE_DIR / 'media'

    if uri.startswith(s_url):
        path = os.path.join(s_root, uri.replace(s_url, ""))
    elif uri.startswith(m_url):
        path = os.path.join(m_root, uri.replace(m_url, ""))
    elif uri.startswith("http"):
        # ถ้าเป็นลิงก์เว็บตรง (http://...) ให้ส่งคืน uri ไปเลย
        return uri
    else:
        return uri

    if not os.path.isfile(path):
        raise Exception(
            f"Media URI must start with STATIC_URL or MEDIA_URL: {uri}"
        )
    return path
