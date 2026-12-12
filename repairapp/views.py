# --- Standard library ---
from datetime import datetime, timedelta
import os  # ลบได้ถ้าไม่ได้ใช้
from django.contrib.staticfiles import finders
# --- Django ---
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.db.models import Q, Count, Case, When, IntegerField, Value
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.timezone import make_aware
from django.views.decorators.http import require_POST, require_GET
from django.template.loader import get_template
# from django.contrib.staticfiles import finders  # ใช้เฉพาะถ้าเอาไปช่วย resolve path

# --- For PDF ---
from xhtml2pdf import pisa

# --- Local apps ---
from .models import RepairRequest, RepairStatusHistory, Room
from .utils.pdf import link_callback


# ===================== Email Notifications =====================


def notify_new_request(obj: RepairRequest):
    subject = f"[แจ้งซ่อมใหม่] {obj.title}"

    room_text = "-"
    if obj.room:
        room_text = f"{obj.room.building} ชั้น {obj.room.floor if obj.room.floor is not None else '-'} · {obj.room.code} - {obj.room.name}"

    message = (
        f"ผู้แจ้ง: {obj.user.username}\n"
        f"ห้อง: {room_text}\n"
        f"ความสำคัญ: {obj.priority}\n"
        f"กำหนดเส้นตาย: {obj.due_at or '-'}\n"
        f"รายละเอียด: {obj.description or '-'}\n"
        f"สถานะ: {obj.get_status_display() if hasattr(obj, 'get_status_display') else obj.status}\n"
    )
    recipients = [settings.DEFAULT_FROM_EMAIL]
    if obj.user.email:
        recipients.append(obj.user.email)
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=True)


def notify_status_changed(obj: RepairRequest, old_status=None, note=None):
    subject = f"[อัปเดตสถานะ] {obj.title} → {obj.get_status_display() if hasattr(obj,'get_status_display') else obj.status}"

    room_text = "-"
    if obj.room:
        room_text = f"{obj.room.building} ชั้น {obj.room.floor if obj.room.floor is not None else '-'} · {obj.room.code} - {obj.room.name}"

    parts = [
        f"ผู้แจ้ง: {obj.user.username}",
        f"ห้อง: {room_text}",
    ]
    if old_status:
        parts.append(f"สถานะเดิม: {old_status}")
    parts.append(f"สถานะใหม่: {obj.get_status_display() if hasattr(obj,'get_status_display') else obj.status}")
    if note:
        parts.append(f"หมายเหตุ: {note}")
    message = "\n".join(parts)

    recipients = [settings.DEFAULT_FROM_EMAIL]
    if obj.user.email:
        recipients.append(obj.user.email)

    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=True)


# ===================== Rooms API (dropdown) =====================

@require_GET
def api_buildings(request):
    buildings = Room.objects.values_list('building', flat=True).distinct().order_by('building')
    return JsonResponse({'buildings': list(buildings)})

@require_GET
def api_floors(request):
    building = request.GET.get('building', '').strip()
    if not building:
        return JsonResponse({'floors': []})

    floors = (Room.objects
              .filter(building=building)
              .exclude(floor__isnull=True)
              .values_list('floor', flat=True)
              .distinct()
              .order_by('floor'))
    return JsonResponse({'floors': list(floors)})

@require_GET
def api_rooms(request):
    building = request.GET.get('building', '').strip()
    floor = request.GET.get('floor', '').strip()

    qs = Room.objects.all()
    if building:
        qs = qs.filter(building=building)
    if floor:
        try:
            qs = qs.filter(floor=int(floor))
        except ValueError:
            qs = qs.none()

    data = [{
        'id': r.id,
        'code': r.code,
        'name': r.name,
        'building': r.building,
        'floor': r.floor
    } for r in qs.order_by('code')]
    return JsonResponse({'rooms': data})


# ===================== Index + Dashboard =====================

def index(request):
    # --- รับพารามิเตอร์ ---
    q         = request.GET.get('q', '').strip()
    status    = request.GET.get('status', '').strip()
    priority  = request.GET.get('priority', '').strip()
    sort      = request.GET.get('sort', '').strip()
    building  = request.GET.get('building', '').strip()
    floor_raw = request.GET.get('floor', '').strip()
    room_id   = request.GET.get('room_id', '').strip()

    floor = None
    if floor_raw:
        try:
            floor = int(floor_raw)
        except ValueError:
            floor = None

    # --- Query หลัก ---
    qs = RepairRequest.objects.select_related('room', 'user').all()

    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if priority:
        qs = qs.filter(priority=priority)
    if building:
        qs = qs.filter(room__building=building)
    if floor is not None:
        qs = qs.filter(room__floor=floor)
    if room_id:
        qs = qs.filter(room_id=room_id)

    # เรียงตามที่เลือก
    if sort == 'due':
        now = timezone.now()
        soon_limit = now + timedelta(hours=24)
        qs = qs.annotate(
            priority_order=Case(
                When(Q(status__in=['pending', 'in_progress']) & Q(due_at__lt=now), then=Value(0)),
                When(Q(status__in=['pending', 'in_progress']) & Q(due_at__gte=now) & Q(due_at__lte=soon_limit), then=Value(1)),
                When(status='pending', then=Value(2)),
                When(status='in_progress', then=Value(3)),
                When(status='completed', then=Value(4)),
                When(status='cancelled', then=Value(5)),
                default=Value(9),
                output_field=IntegerField(),
            )
        ).order_by('priority_order', 'due_at', '-created_at')
    else:
        qs = qs.order_by('-created_at')

    # --------- สถิติ + กราฟสถานะ (อิง qs หลังกรอง) ---------
    qs_for_agg = qs.order_by()

    order_keys = ['pending', 'in_progress', 'completed', 'cancelled']
    th_map = {
        'pending': 'รอดำเนินการ',
        'in_progress': 'กำลังซ่อม',
        'completed': 'ซ่อมเสร็จแล้ว',
        'cancelled': 'ยกเลิก',
    }

    status_counts = qs_for_agg.values('status').annotate(total=Count('id'))
    count_map = {row['status']: row['total'] for row in status_counts}

    chart_labels = [th_map[k] for k in order_keys]
    chart_data = [count_map.get(k, 0) for k in order_keys]
    total_count = qs_for_agg.count()

    cards = {
        'total': total_count,
        'pending': count_map.get('pending', 0),
        'in_progress': count_map.get('in_progress', 0),
        'completed': count_map.get('completed', 0),
        'cancelled': count_map.get('cancelled', 0),
    }

    # --------- การ์ดรวมทั้งระบบ (ไม่อิงตัวกรอง) ---------
    all_counts = RepairRequest.objects.values('status').annotate(total=Count('id'))
    all_map = {r['status']: r['total'] for r in all_counts}
    global_cards = {
        'total': RepairRequest.objects.count(),
        'pending': all_map.get('pending', 0),
        'in_progress': all_map.get('in_progress', 0),
        'completed': all_map.get('completed', 0),
        'cancelled': all_map.get('cancelled', 0),
    }

    # --------- Top 5 อาคาร (อิง qs หลังกรอง) ---------
    top_buildings = qs.values('room__building').annotate(total=Count('id')).order_by('-total')[:5]
    loc_labels = [row['room__building'] or 'ไม่ระบุ' for row in top_buildings]
    loc_data   = [row['total'] for row in top_buildings]

    # --- เตรียม dropdown อาคาร/ชั้น/ห้อง ---
    buildings = sorted([b for b in Room.objects.values_list('building', flat=True).distinct() if b])

    floors = []
    if building:
        floors_qs = Room.objects.filter(building=building).values_list('floor', flat=True).distinct()
        floors = sorted([f for f in floors_qs if f is not None])

    room_qs = Room.objects.all()
    if building:
        room_qs = room_qs.filter(building=building)
    if floor is not None:
        room_qs = room_qs.filter(floor=floor)
    rooms = room_qs.order_by('code')

    # --- แบ่งหน้า ---
    paginator = Paginator(qs, 10)
    page_number = request.GET.get('page') or 1
    page_obj = paginator.get_page(page_number)

    context = {
        'repairs': page_obj.object_list,
        'page_obj': page_obj,
        'paginator': paginator,

        # ตัวกรอง
        'q': q,
        'status_selected': status,
        'priority_selected': priority,
        'sort': sort,
        'building_selected': building,
        'floor_selected': floor_raw,
        'room_selected': room_id,

        # dropdown
        'buildings': buildings,
        'floors': floors,
        'rooms': rooms,

        # Dashboard / Charts
        'cards': cards,
        'global_cards': global_cards,
        'chart_labels': chart_labels,
        'chart_data': chart_data,
        'total_count': total_count,
        'loc_labels': loc_labels,
        'loc_data': loc_data,

        'now': timezone.now(),
        'due_soon_hours': 24,
    }
    return render(request, 'repairapp/index.html', context)


# ===================== CRUD =====================

@login_required
def create_request(request):
    if request.method == 'POST':
        title       = request.POST.get('title', '').strip()
        description = request.POST.get('description', '').strip()
        priority    = request.POST.get('priority', 'normal').strip()
        room_id     = request.POST.get('room_id', '').strip()
        due_str     = request.POST.get('due_at', '').strip()

        # ถ้าโมเดลไม่มี allow_contact ให้ลบบรรทัดนี้
        allow_contact = request.POST.get('allow_contact') == '1'

        rooms = Room.objects.all().order_by('code')

        if not title:
            messages.error(request, 'กรุณากรอกหัวข้อ')
            return render(request, 'repairapp/create_request.html', {
                'title': title, 'description': description, 'priority': priority,
                'allow_contact': 1 if allow_contact else 0, 'rooms': rooms,
            })

        due_at = None
        if due_str:
            try:
                dt = datetime.fromisoformat(due_str)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt, timezone.get_current_timezone())
                due_at = dt
            except Exception:
                messages.error(request, 'รูปแบบกำหนดวันส่งงานไม่ถูกต้อง')
                return render(request, 'repairapp/create_request.html', {
                    'title': title, 'description': description, 'priority': priority,
                    'allow_contact': 1 if allow_contact else 0, 'rooms': rooms
                })

        room_obj = Room.objects.filter(id=room_id).first() if room_id else None

        obj = RepairRequest.objects.create(
            user=request.user,
            title=title,
            description=description,
            priority=priority or 'normal',
            room=room_obj,
            due_at=due_at,
            # ถ้าโมเดลไม่มี allow_contact ให้ลบบรรทัดนี้
            allow_contact=allow_contact,
        )

        file_obj = request.FILES.get('image')
        if file_obj:
            obj.image = file_obj
            obj.save()

        notify_new_request(obj)
        messages.success(request, 'ส่งแจ้งซ่อมเรียบร้อย')
        return redirect('index')

    return render(request, 'repairapp/create_request.html', {
        'priority': 'normal',
        'allow_contact': 1,
    })


@login_required
def edit_request(request, pk):
    repair = get_object_or_404(RepairRequest, pk=pk)
    if not (repair.user_id == request.user.id or request.user.is_staff):
        raise PermissionDenied("คุณไม่มีสิทธิ์แก้ไขรายการนี้")

    if request.method == 'POST':
        repair.title       = request.POST.get('title', '').strip()
        repair.description = request.POST.get('description', '').strip()
        repair.priority    = request.POST.get('priority', 'normal')

        # ถ้าโมเดลไม่มี allow_contact ให้คอมเมนต์บรรทัดนี้
        repair.allow_contact = True if request.POST.get('allow_contact') else False

        due_at_str = request.POST.get('due_at', '').strip()
        if due_at_str:
            try:
                repair.due_at = make_aware(datetime.strptime(due_at_str, "%Y-%m-%dT%H:%M"))
            except ValueError:
                messages.error(request, 'รูปแบบวันเวลาผิด (ใช้รูปแบบ datetime-local)')
        else:
            repair.due_at = None

        room_id = request.POST.get('room_id', '').strip()
        repair.room = Room.objects.filter(id=room_id).first() if room_id else None

        file_obj = request.FILES.get('image')
        if file_obj:
            repair.image = file_obj

        repair.save()
        messages.success(request, 'บันทึกเรียบร้อย')
        return redirect('index')

    return render(request, 'repairapp/edit_request.html', {'repair': repair})


@login_required
def delete_request(request, pk):
    repair = get_object_or_404(RepairRequest, pk=pk)
    if not (repair.user_id == request.user.id or request.user.is_staff):
        raise PermissionDenied("คุณไม่มีสิทธิ์ลบรายการนี้")

    if request.method == 'POST':
        title = repair.title
        repair.delete()
        messages.success(request, f'ลบรายการ “{title}” เรียบร้อย')
        return redirect('index')
    return render(request, 'repairapp/confirm_delete.html', {'repair': repair})


@login_required
@require_POST
def update_status(request, pk):
    repair = get_object_or_404(RepairRequest, pk=pk)
    if not request.user.is_staff:
        raise PermissionDenied("คุณไม่มีสิทธิ์เปลี่ยนสถานะรายการนี้")

    new_status = request.POST.get('status')
    note = request.POST.get('note', '').strip()

    valid_statuses = dict(RepairRequest.STATUS_CHOICES).keys()
    if new_status in valid_statuses:
        old_status_display = getattr(repair, 'get_status_display', lambda: repair.status)()

        repair.status = new_status
        repair.save()

        RepairStatusHistory.objects.create(
            repair_request=repair,
            status=new_status,
            note=note or None,
            updated_by=request.user
        )

        notify_status_changed(repair, old_status=old_status_display, note=note or None)

        messages.success(
            request,
            f'อัปเดตสถานะจาก “{old_status_display}” เป็น “{repair.get_status_display()}” เรียบร้อย'
            + (f' (หมายเหตุ: {note})' if note else '')
        )
    else:
        messages.error(request, 'สถานะไม่ถูกต้อง')

    return redirect('index')


# ===================== Export CSV & PDF =====================

import csv

def export_repairs_csv(request):
    q         = request.GET.get('q', '').strip()
    status    = request.GET.get('status', '').strip()
    priority  = request.GET.get('priority', '').strip()
    building  = request.GET.get('building', '').strip()
    floor_raw = request.GET.get('floor', '').strip()
    room_id   = request.GET.get('room_id', '').strip()

    floor = None
    if floor_raw:
        try:
            floor = int(floor_raw)
        except ValueError:
            floor = None

    qs = RepairRequest.objects.select_related('room', 'user').all()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if priority:
        qs = qs.filter(priority=priority)
    if building:
        qs = qs.filter(room__building=building)
    if floor is not None:
        qs = qs.filter(room__floor=floor)
    if room_id:
        qs = qs.filter(room_id=room_id)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = "attachment; filename*=UTF-8''repairs_export.csv"
    response.write('\ufeff')  # UTF-8 BOM
    writer = csv.writer(response)

    writer.writerow(['ผู้แจ้ง', 'หัวข้อ', 'อาคาร', 'ชั้น', 'ห้อง', 'สถานะ', 'กำหนดส่ง', 'วันที่แจ้ง'])
    tz = timezone.get_current_timezone()
    for r in qs:
        due_str = r.due_at.astimezone(tz).strftime('%d/%m/%Y %H:%M') if r.due_at else '-'
        created_str = r.created_at.astimezone(tz).strftime('%d/%m/%Y %H:%M')
        writer.writerow([
            getattr(r.user, 'username', '-'),
            r.title or '',
            getattr(r.room, 'building', '-') if r.room else '-',
            getattr(r.room, 'floor', '-') if r.room and r.room.floor is not None else '-',
            f"{r.room.code} - {r.room.name}" if r.room else '-',
            getattr(r, 'get_status_display', lambda: r.status)(),
            due_str,
            created_str,
        ])
    return response


def export_pdf(request):
    q         = request.GET.get('q', '').strip()
    status    = request.GET.get('status', '').strip()
    priority  = request.GET.get('priority', '').strip()
    building  = request.GET.get('building', '').strip()
    floor_raw = request.GET.get('floor', '').strip()
    room_id   = request.GET.get('room_id', '').strip()

    floor = None
    if floor_raw:
        try:
            floor = int(floor_raw)
        except ValueError:
            floor = None

    qs = RepairRequest.objects.select_related("user", "room").all()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if priority:
        qs = qs.filter(priority=priority)
    if building:
        qs = qs.filter(room__building=building)
    if floor is not None:
        qs = qs.filter(room__floor=floor)
    if room_id:
        qs = qs.filter(room_id=room_id)

    context = {
        "generated_at": timezone.localtime(),
        "items": qs.order_by("-created_at"),
        "org_name": "โรงเรียน/มหาวิทยาลัยของคุณ",
        "project_name": "ระบบติดตามและแจ้งซ่อมอุปกรณ์ห้องเรียน",
        "filters": {
            "q": q, "status": status, "priority": priority,
            "building": building, "floor": floor_raw, "room_id": room_id
        }
    }

    # ✅ render template -> เกิดตัวแปร html ขึ้นตรงนี้
    template = get_template("repairapp/repairs_pdf.html")
    html = template.render(context, request=request)

    response = HttpResponse(content_type='application/pdf; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="repair_report.pdf"'

    # ✅ ใช้ html ที่ render แล้ว
    pisa_status = pisa.CreatePDF(
        src=html.encode("utf-8"),
        dest=response,
        link_callback=link_callback,
        encoding="utf-8"
    )
    if pisa_status.err:
        return HttpResponse("มีข้อผิดพลาดในการสร้าง PDF", status=500)
    return response


def link_callback(uri, rel):
    """
    Map URL (/static/... หรือ /media/...) -> path บนดิสก์ เพื่อให้ xhtml2pdf เปิดไฟล์ได้
    """
    if uri.startswith(settings.STATIC_URL):
        # ตัด prefix /static/ ออก แล้วให้ staticfiles finders หาไฟล์จริง
        path = uri.replace(settings.STATIC_URL, "", 1)
        found = finders.find(path)
        if found:
            return found
        # fallback หาก finders ไม่เจอ
        return os.path.join(settings.BASE_DIR, "static", path)

    if uri.startswith(settings.MEDIA_URL):
        path = uri.replace(settings.MEDIA_URL, "", 1)
        return os.path.join(settings.MEDIA_ROOT, path)

    # กรณีเป็น URL อื่น ๆ
    return uri


# ===================== Auth (Custom) =====================

def login_view(request):
    if request.method == 'POST':
        username = request.POST.get('username','').strip()
        password = request.POST.get('password','')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            messages.success(request, 'เข้าสู่ระบบสำเร็จ')
            return redirect('index')
        messages.error(request, 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง')
        return render(request, 'repairapp/login.html')
    return render(request, 'repairapp/login.html')

def logout_view(request):
    logout(request)
    messages.info(request, 'ออกจากระบบแล้ว')
    return redirect('login')

def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email    = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')

        context = {'username': username, 'email': email}

        if not username or not email or not password or not password2:
            context['error'] = 'กรอกข้อมูลให้ครบถ้วน'
            return render(request, 'repairapp/register.html', context)

        try:
            validate_email(email)
        except ValidationError:
            context['error'] = 'รูปแบบอีเมลไม่ถูกต้อง'
            return render(request, 'repairapp/register.html', context)

        if password != password2:
            context['error'] = 'รหัสผ่านทั้งสองช่องไม่ตรงกัน'
            return render(request, 'repairapp/register.html', context)

        if User.objects.filter(username=username).exists():
            context['error'] = 'มีชื่อผู้ใช้นี้แล้ว'
            return render(request, 'repairapp/register.html', context)

        if User.objects.filter(email__iexact=email).exists():
            context['error'] = 'มีอีเมลนี้ในระบบแล้ว'
            return render(request, 'repairapp/register.html', context)

        user = User.objects.create_user(username=username, email=email, password=password)
        messages.success(request, 'สมัครสมาชิกสำเร็จ และเข้าสู่ระบบเรียบร้อย')
        return redirect('index')

    return render(request, 'repairapp/register.html')

@login_required
def request_history(request, pk):
    repair = get_object_or_404(RepairRequest, pk=pk)
    if not (repair.user_id == request.user.id or request.user.is_staff):
        raise PermissionDenied("คุณไม่มีสิทธิ์ดูประวัติของรายการนี้")

    histories = (RepairStatusHistory.objects
                 .filter(repair_request=repair)
                 .select_related('updated_by')
                 .order_by('-updated_at'))

    return render(request, 'repairapp/history.html', {
        'repair': repair,
        'histories': histories,
    })

