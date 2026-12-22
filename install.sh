#!/usr/bin/env bash
# تنصيب بيت السادس أو تحديثه (أوبنتو أو ديبيان):
#   sudo bash install.sh
# يسألك عن التوكن والمالك وإنت تكتبهن. ما تحتاج تفتح أي ملف.
set -euo pipefail

HOME_DIR=/opt/bait-alsades
DATA=/var/lib/bait-alsades
export BAIT_SECRETS=/etc/bait-alsades/secrets
SOURCE=$(cd "$(dirname "$0")" && pwd)

say()  { printf '\n\033[1;36m▸ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✔\033[0m %s\n' "$*"; }
stop() { printf '\n\033[1;31m✖ %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || stop "شغّله بـ sudo:  sudo bash install.sh"
[ -f "$SOURCE/main.py" ] || stop "شغّل السكربت من مجلد البوت."
command -v systemctl >/dev/null || stop "هالسكربت يحتاج سيرفر لينكس بي systemd."

say "الأدوات"
if ! { command -v git && python3 -c 'import ensurepip, venv'; } >/dev/null 2>&1; then
  command -v apt-get >/dev/null || stop "نصّب git و python3-venv، وارجع شغّل السكربت."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq || true  # مصدر ثاني خربان بالسيرفر ما يوگفنا
  apt-get install -y -qq git python3 python3-venv >/dev/null || stop "ما تنصبت الأدوات. الخطأ فوق."
fi
ok "جاهزة"

say "ملفات البوت"
systemctl stop bait 2>/dev/null || true
id bait >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin bait
install -d -m 755 "$HOME_DIR"
if [ "$SOURCE" != "$HOME_DIR/app" ]; then
  rm -rf "$HOME_DIR/app.new"
  install -d -m 755 "$HOME_DIR/app.new"
  # الكود بس: بيانات البوت القديم وأسراره ما تنّسخ لهنا
  tar -C "$SOURCE" --exclude=./.venv --exclude=./venv --exclude=./.env --exclude='./*.db*' --exclude=./bot_settings.json \
      --exclude=./data --exclude=./backups --exclude=./logs --exclude=__pycache__ -cf - . | tar -C "$HOME_DIR/app.new" -xf -
  rm -rf "$HOME_DIR/app"
  mv "$HOME_DIR/app.new" "$HOME_DIR/app"
fi
chown -R root:root "$HOME_DIR/app"
chmod -R go=rX "$HOME_DIR/app"
ok "بـ $HOME_DIR/app"

say "المكتبات (دقيقة أو أقل)"
VENV=$HOME_DIR/venv
if ! "$VENV/bin/python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  rm -rf "$VENV"
  if python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    python3 -m venv "$VENV"
  else
    # بايثون السيرفر قديم: ننزل واحد حديث للبوت وحده، وبايثون السيرفر ما ينلمس
    python3 -m venv "$HOME_DIR/tools"
    "$HOME_DIR/tools/bin/pip" install -q uv
    UV_PYTHON_INSTALL_DIR=$HOME_DIR/python "$HOME_DIR/tools/bin/uv" venv -q --seed --managed-python --python 3.13 "$VENV"
  fi
fi
"$VENV/bin/python" -m pip install -q --disable-pip-version-check -r "$HOME_DIR/app/requirements.txt"
chmod -R go=rX "$HOME_DIR"
ok "$("$VENV/bin/python" --version)"

say "البيانات"
install -d -m 700 -o bait -g bait "$DATA"
if [ -f "$DATA/users.db" ]; then
  ok "بيانات البوت موجودة وباقية مثل ما هي"
else
  OLD=""
  [ -f "$SOURCE/users.db" ] && OLD=$SOURCE
  if [ -z "$OLD" ] && [ -t 0 ]; then
    echo "  عندك بيانات من البوت القديم؟ وگف البوت القديم، واكتب مسار مجلده (اللي بي users.db)."
    read -r -p "  المسار (Enter: ماكو) ▸ " OLD
  fi
  if [ -n "$OLD" ]; then
    [ -f "$OLD/users.db" ] || stop "ما لگيت users.db بـ $OLD"
    for file in users.db users.db-wal exams.db exams.db-wal bot_settings.json; do
      if [ -f "$OLD/$file" ]; then install -m 600 -o bait -g bait "$OLD/$file" "$DATA/$file"; fi
    done
    ok "انّسخت من $OLD (والأصل باقي مكانه)"
  else
    ok "بداية جديدة"
  fi
fi

if [ ! -s "$BAIT_SECRETS" ]; then
  # النسخة اللي قبلها چانت تحفظهن بـ .env: ناخذهن مرة وحدة
  [ -f "$SOURCE/.env" ] && install -D -m 600 "$SOURCE/.env" "$HOME_DIR/app/.env"
  (cd "$HOME_DIR/app" && "$VENV/bin/python" main.py setup) || stop "التجهيز ما كمل. ارجع شغّل: sudo bash install.sh"
  rm -f "$HOME_DIR/app/.env"
fi
chown root:root "$BAIT_SECRETS"
chmod 600 "$BAIT_SECRETS"

say "التشغيل"
install -m 644 "$HOME_DIR/app/deploy/bait.service" /etc/systemd/system/bait.service
install -m 755 "$HOME_DIR/app/deploy/bait" /usr/local/bin/bait
systemctl daemon-reload
systemctl enable -q bait
systemctl restart bait
RUN=$(systemctl show bait -p InvocationID --value)  # سجل هالتشغيلة بس، مو اللي قبلها
for _ in $(seq 30); do
  sleep 1
  if grep -q "البوت يشتغل" <<<"$(journalctl "_SYSTEMD_INVOCATION_ID=$RUN" --no-pager 2>/dev/null)"; then
    printf '\n\033[1;32m🎉 البوت يشتغل! افتحه بتليگرام ودز /start\033[0m\n'
    if [ -f "$SOURCE/.env" ] && [ "$SOURCE" != "$HOME_DIR/app" ]; then
      echo "   ملف $SOURCE/.env بي التوكن وما بعد نحتاجه: احذفه."
    fi
    printf '\n   bait            الأوامر\n   bait logs       السجل\n   bait update     تحديث\n   bait settings   تغيير التوكن أو المفتاح\n\n'
    exit 0
  fi
done
journalctl -u bait -n 25 --no-pager || true
stop "ما اشتغل خلال 30 ثانية. هذا آخر السجل فوق، دزه للمطور."
