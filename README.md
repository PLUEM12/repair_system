Repair System
ระบบแจ้งซ่อมที่พัฒนาด้วย Django

ฟีเจอร์
แจ้งซ่อมพร้อมแนบรูปภาพ
แจ้งเตือนสถานะการแจ้งซ่อมผ่านอีเมล
วิธีติดตั้งและรัน
Clone โปรเจกต์ git clone https://github.com/PLUEM12/repair_system.git
สร้าง virtual environment และติดตั้งไลบรารี python -m venv .venv .venv\Scripts\activate pip install -r requirements.txt
สร้างไฟล์ .env แล้วใส่ค่า SECRET_KEY='your-secret-key' DEBUG=True
สร้างฐานข้อมูลและรันเว็บ python manage.py migrate python manage.py runserver
