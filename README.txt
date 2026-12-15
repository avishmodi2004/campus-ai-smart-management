CampusAI V6 – automatic timed face capture
Install: python -m pip install -r requirements.txt
Run: python app.py
Open http://localhost:5000
Admin: admin / Admin123!
Back up campus.db before copying it into this folder. Register a clear single-face photo, start a class as teacher, log in as student and select Scan face. Follow open/closed/open prompts; frames are captured automatically and matched to the logged-in ID on the server. Basic blink check is not robust anti-spoofing. Local consent-based demo only. Python 3.10/3.11 recommended; dlib may require C++ Build Tools and CMake on Windows.

V9: Eye movement scanner. Use Python 3.10 or 3.11. Install requirements. Keep head still and look straight, then move eyes as instructed. Each step has 10 seconds. Retry using the scan button. MediaPipe iris tracking is basic liveness, not replay-proof. Webcam and dependency installation not tested here.

V10 setup: install Tesseract OCR for Windows separately. In PowerShell before python app.py:
$env:TESSERACT_CMD = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
For important notice email (Gmail example, use app password with 2-step verification):
$env:SMTP_HOST = 'smtp.gmail.com'
$env:SMTP_PORT = '587'
$env:SMTP_USER = 'your-email@gmail.com'
$env:SMTP_PASSWORD = 'your-app-password'
Existing users: edit details to add email. Back up campus.db before migration. Existing case-insensitive duplicate IDs must be resolved before startup. OCR verifies printed ID only, not card authenticity. Removed attendance cannot be re-marked; restoration UI is not included. Email is sent synchronously and failures are counted, not retried automatically.

V12: JWT access cookie expires after 15 minutes; sign in again (no refresh token). Set SECRET_KEY to a long random secret for persistent tokens. Set COOKIE_SECURE=1 only when using HTTPS. Admin username changes do not change internal ID. Existing email addresses must be verified via Edit details before notices are emailed. Configure SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD before sending OTP. OTP confirms inbox access, not identity. Default admin credentials should be changed immediately.
