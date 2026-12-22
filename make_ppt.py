from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)

BG = RGBColor(243, 238, 252)       # #F3EEFC
PRIMARY = RGBColor(124, 58, 237)   # #7C3AED
DARK = RGBColor(23, 19, 47)        # #17132F
MUTED = RGBColor(107, 100, 128)    # #6B6480
CARD = RGBColor(249, 245, 255)     # #F9F5FF

slides_data = [
    ("CampusAI: Smart Campus Management System",
     "IPS Academy · School of Computer Application\nAI-Powered Attendance, Academics, Coding Arena & Campus Automation",
     ["Presented by: Avish Modi", "Tech Stack: Python (Flask), SQLite, Gemini AI, Monaco Editor"]),
    ("1. Problem Statement",
     "Challenges in Traditional Campus Management",
     ["Manual attendance is time-consuming and prone to proxy attendance.",
      "No centralized platform for syllabus-aligned AI quizzes & practice tests.",
      "Lack of real-time academic performance tracking & coding practice.",
      "Scattered communication for timetables, notices, and holiday alerts."]),
    ("2. Proposed Solution — CampusAI",
     "Unified Smart Campus Platform",
     ["Role-based portals for Admin, Teachers, and Students.",
      "Face Recognition + Eye-Movement Liveness Attendance (with 5-min class timer).",
      "AI-Powered Syllabus Extraction, Quiz & Practice Test Generator.",
      "Built-in Coding Arena (9 languages) & AI-Verified Daily Tasks."]),
    ("3. System Architecture & Tech Stack",
     "Modern Full-Stack Architecture",
     ["Backend: Python Flask Blueprints (app.py, academic.py)",
      "Database: SQLite (campus.db) with safe schema migrations",
      "Authentication: JWT (HttpOnly cookies), CSRF protection, First-Time Setup",
      "AI Engine: Google Gemini API (gemini-3.5-flash-lite)",
      "Frontend: HTML5, CSS3 (Lavender AI Design System), JavaScript, Lucide Icons"]),
    ("4. Security & Smart Authentication",
     "Role-Based Access & Password Lifecycle",
     ["Unified Login: Single login form auto-routes Admin, Teacher, or Student.",
      "Multiple Admins: Create and manage multiple admin accounts.",
      "First-Time Setup: Students must update their name & password on first login.",
      "AI-Verified Password Reset: 5-minute temporary password after AI validation."]),
    ("5. Smart Attendance & Class Sessions",
     "Anti-Proxy AI Attendance System",
     ["Teachers start/end class sessions with an automatic 5-minute attendance window.",
      "Students mark attendance via Face Recognition + Eye-Movement Liveness.",
      "Server-side holiday restrictions prevent classes/attendance on holidays.",
      "Admin CSV/Excel export and removed-attendance audit log."]),
    ("6. AI Syllabus, Quizzes & Practice Tests",
     "Curriculum-Aligned Learning",
     ["Admin uploads Semester/Subject Syllabus PDFs & Question Papers.",
      "Gemini AI extracts Subjects, Units & Topics into structured JSON.",
      "Cascading Semester -> Subject -> Unit -> Topic selection.",
      "Timed Practice Tests, Mock Exams & Teacher-converted MCQ/Written Tests."]),
    ("7. Coding Arena, Daily Tasks & Analytics",
     "Gamified Learning & Performance Tracking",
     ["Coding Arena: Monaco Editor supporting Python, Java, C, C++, JS, SQL, HTML, CSS, React.",
      "AI Daily Tasks: Students upload proof images verified by Gemini AI for XP.",
      "Leaderboard & Achievements: Server-calculated rankings & unlockable badges.",
      "Teacher Alerts: Auto-alerts to Subject & Class Teacher on missed deadlines."]),
    ("8. Timetable, Notices & Academic Calendar",
     "Campus Operations & Scheduling",
     ["Separate Class Timetable & Exam Timetable uploads (PDF/Image) + List View.",
      "Campus Notices with College Email & Personal Student messaging.",
      "Interactive Monthly/Weekly/Daily Academic Calendar with conflict warnings.",
      "Campus Assistant AI Chatbot for instant student/teacher record lookup."]),
    ("9. Conclusion & Future Scope",
     "Thank You!",
     ["Deployed live on Render Cloud (campus-ai-smart-management.onrender.com).",
      "Future Scope: Mobile App (Flutter), Push Notifications, Biometric Hardware Sync.",
      "Questions & Live Demo?"])
]

blank_layout = prs.slide_layouts[6]
for idx, (title, subtitle, bullets) in enumerate(slides_data):
    slide = prs.slides.add_slide(blank_layout)
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = BG

    # Header bar
    tb = slide.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.7), Inches(1.2))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(32 if idx == 0 else 28)
    p.font.bold = True
    p.font.color.rgb = PRIMARY if idx == 0 else DARK

    p2 = tf.add_paragraph()
    p2.text = subtitle
    p2.font.size = Pt(16)
    p2.font.color.rgb = MUTED

    # Content card
    card = slide.shapes.add_shape(1, Inches(0.8), Inches(2.0), Inches(11.7), Inches(4.7))
    card.fill.solid()
    card.fill.fore_color.rgb = CARD
    card.line.color.rgb = RGBColor(222, 210, 243)

    bt = slide.shapes.add_textbox(Inches(1.2), Inches(2.3), Inches(10.9), Inches(4.2))
    btf = bt.text_frame
    btf.word_wrap = True
    for i, b in enumerate(bullets):
        bp = btf.paragraphs[0] if i == 0 else btf.add_paragraph()
        bp.text = f"•  {b}"
        bp.font.size = Pt(20)
        bp.font.color.rgb = DARK
        bp.space_after = Pt(14)

prs.save("CampusAI_Presentation.pptx")
print("Saved CampusAI_Presentation.pptx successfully!")
