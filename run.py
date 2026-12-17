"""تشغيل نظام مكتبة معهد مصر العالي.

    python run.py           تشغيل عادي (للاستخدام اليومي على شبكة المعهد)
    python run.py --dev     وضع التطوير (يعيد التحميل تلقائيًا عند تعديل الكود)
"""
import os
import socket
import sys

from library import create_app

app = create_app()
PORT = int(os.environ.get("PORT", "5000"))


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    print("\n  مكتبة معهد مصر العالي")
    print(f"  من هذا الجهاز:        http://localhost:{PORT}")
    print(f"  من أي جهاز على الشبكة: http://{lan_ip()}:{PORT}\n")
    if "--dev" in sys.argv:
        app.run(host="127.0.0.1", port=PORT, debug=True)
    else:
        from waitress import serve
        serve(app, host="0.0.0.0", port=PORT, threads=8)
