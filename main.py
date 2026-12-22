"""نقطة التشغيل: python main.py

python main.py setup            يسأل عن التوكن والمالك من جديد
python main.py restore FILE     يرجع نسخة احتياطية (والبوت واگف)
"""

from bot.wizard import ready

if __name__ == "__main__":
    ready()  # إذا التوكن أو المالك ناقص يسأل عنه هنا

    from bot.app import run

    run()
