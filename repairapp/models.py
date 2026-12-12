from django.conf import settings
from django.db import models
from datetime import timedelta
from django.utils import timezone



class Room(models.Model):
    code = models.CharField(max_length=20, verbose_name='รหัสห้อง')
    name = models.CharField(max_length=100, blank=True, verbose_name='ชื่อห้อง')
    building = models.CharField(max_length=100, verbose_name='อาคาร')
    # ✅ เพิ่มชั้น (อนุญาตให้ว่างได้เพื่อไม่พังกับข้อมูลเก่า)
    floor = models.IntegerField(null=True, blank=True, verbose_name='ชั้น')
    note = models.TextField(blank=True, verbose_name='บันทึกเพิ่มเติม')

    def __str__(self):
        # เผื่อ floor เป็น None
        fl = self.floor if self.floor is not None else '-'
        return f"{self.building} ชั้น {fl} · {self.code} - {self.name}"


class RepairRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'รอดำเนินการ'),
        ('in_progress', 'กำลังซ่อม'),
        ('completed', 'ซ่อมเสร็จแล้ว'),
        ('cancelled', 'ยกเลิก'),
    ]
    PRIORITY_CHOICES = [
        ('low', 'ต่ำ'),
        ('normal', 'ปกติ'),
        ('high', 'สูง'),
    ]

    # ใช้ AUTH_USER_MODEL เพื่อยืดหยุ่นกว่าอ้างอิง User ตรง ๆ
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name='ผู้แจ้ง')

    title = models.CharField(max_length=200, verbose_name='หัวข้อ')
    description = models.TextField(blank=True, verbose_name='รายละเอียด')
    location = models.CharField(max_length=200, verbose_name='สถานที่/อุปกรณ์')

    # ใหม่: ความสำคัญ / อนุญาตติดต่อกลับ / เส้นตาย / ห้อง
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='normal', verbose_name='ความสำคัญ')
    allow_contact = models.BooleanField(default=True, verbose_name='อนุญาตให้ติดต่อกลับ')
    due_at = models.DateTimeField(null=True, blank=True, verbose_name='กำหนดเส้นตาย')

    @property
    def is_overdue(self):
        return self.due_at and self.due_at < timezone.now() and self.status != 'completed'

    @property
    def is_due_soon(self):
        return self.due_at and timezone.now() <= self.due_at <= timezone.now() + timedelta(
            days=3) and self.status != 'completed'

    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, blank=True, verbose_name='ห้อง')

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending', verbose_name='สถานะ')
    image = models.ImageField(upload_to='repairs/', blank=True, null=True, verbose_name='รูปแนบ')

    created_at = models.DateTimeField(auto_now_add=True, verbose_name='วันที่แจ้ง')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='อัปเดตล่าสุด')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'งานแจ้งซ่อม'
        verbose_name_plural = 'งานแจ้งซ่อม'

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    def is_overdue(self):
        """เลยกำหนด (เฉพาะงานที่ยังไม่เสร็จ)"""
        if not self.due_at or self.status == 'completed':
            return False
        return self.due_at < timezone.now()

    def is_due_soon(self, hours=24):
        """ใกล้ครบกำหนดภายใน N ชั่วโมง (เฉพาะงานที่ยังไม่เสร็จ)"""
        if not self.due_at or self.status == 'completed':
            return False
        return timezone.now() <= self.due_at <= timezone.now() + timedelta(hours=hours)


class RepairStatusHistory(models.Model):
    repair_request = models.ForeignKey(
        'RepairRequest',
        on_delete=models.CASCADE,
        related_name="status_history",
        verbose_name='งานแจ้งซ่อม'
    )
    status = models.CharField(max_length=20, choices=RepairRequest.STATUS_CHOICES, verbose_name='สถานะ')

    note = models.TextField(blank=True, null=True, verbose_name='หมายเหตุ')
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,               # หรือ User ถ้าใช้ get_user_model()
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='status_updates',
        verbose_name='ผู้ปรับสถานะ'
    )

    updated_at = models.DateTimeField(auto_now_add=True, verbose_name='เวลาเปลี่ยนสถานะ')

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'ประวัติสถานะ'
        verbose_name_plural = 'ประวัติสถานะ'

    def __str__(self):
        who = self.updated_by.username if self.updated_by else 'system'
        return f"{self.repair_request.title} - {self.get_status_display()} by {who}"


