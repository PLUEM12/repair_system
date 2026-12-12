from django.contrib import admin
from django.utils.html import format_html

from .models import Room, RepairRequest, RepairStatusHistory


# ===== Inline: ประวัติการเปลี่ยนสถานะ =====
class RepairStatusHistoryInline(admin.TabularInline):
    model = RepairStatusHistory
    extra = 0
    fields = ('status', 'note', 'updated_by', 'updated_at')
    readonly_fields = ('updated_at',)

# ===== Room Admin =====
@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'building', 'floor')
    list_filter = ('building', 'floor')
    search_fields = ('code', 'name', 'building')


# ===== RepairRequest Admin =====
@admin.register(RepairRequest)
class RepairRequestAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'title', 'user', 'room', 'priority', 'status',
        'due_at', 'created_at', 'updated_at', 'image_preview'
    )
    list_filter = ('status', 'priority', 'created_at', 'room__building', 'room__floor')
    search_fields = ('title', 'description', 'room__code', 'room__name', 'user__username')
    inlines = [RepairStatusHistoryInline]

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="height:60px;border-radius:6px;" />', obj.image.url)
        return '-'
    image_preview.short_description = 'พรีวิวรูป'


# ===== RepairStatusHistory Admin =====
@admin.register(RepairStatusHistory)
class RepairStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('repair_request', 'status', 'updated_by', 'updated_at', 'short_note')
    list_filter = ('status', 'updated_at', 'updated_by')
    search_fields = ('repair_request__title', 'note', 'updated_by__username')

    def short_note(self, obj):
        if obj.note:
            return (obj.note[:50] + '...') if len(obj.note) > 50 else obj.note
        return '-'
    short_note.short_description = 'หมายเหตุ'
