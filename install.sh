#!/usr/bin/env bash
# تنصيب جنطة السادس الاعدادي أو تحديثه (أوبنتو أو ديبيان):
#   sudo bash install.sh
# يسألك عن التوكن والمالك وإنت تكتبهن. ما تحتاج تفتح أي ملف.
# البوت الشغّال ما يوگف لحد ما كلشي يجهز وينفحص، فإذا صار خطأ يبقى مثل ما هو.
set -euo pipefail

HOME_DIR=/opt/bait-alsades
APP=$HOME_DIR/app
VENV=$HOME_DIR/venv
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
id bait >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin bait
install -d -m 755 "$HOME_DIR"
if [ "$SOURCE" != "$APP" ]; then
  rm -rf "$APP.new"
  install -d -m 755 "$APP.new"
  # الكود بس: بيانات البوت القديم وأسراره ما تنّسخ لهنا
  tar -C "$SOURCE" --exclude=./.venv --exclude=./venv --exclude=./.env --exclude='./*.db*' --exclude=./bot_settings.json \
      --exclude=./data --exclude=./backups --exclude=./logs --exclude=__pycache__ -cf - . | tar -C "$APP.new" -xf -
  rm -rf "$APP"
  mv "$APP.new" "$APP"
fi
chown -R root:root "$APP"
chmod -R go=rX "$APP"
ok "بـ $APP"

say "المكتبات (دقيقة أو أقل)"
# كل قائمة مكتبات إلها مجلدها: الجديدة تنزل يم القديمة، والتبديل لحظة وحدة
LIBS=$HOME_DIR/libs/$(sha256sum "$APP/requirements.txt" | cut -c1-12)
if ! "$LIBS/bin/python" -c 'import aiogram' 2>/dev/null; then
  rm -rf "$LIBS"
  install -d -m 755 "$HOME_DIR/libs"
  if python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    python3 -m venv "$LIBS"
  else
    # بايثون السيرفر قديم: ننزل واحد حديث للبوت وحده، وبايثون السيرفر ما ينلمس
    python3 -m venv "$HOME_DIR/tools"
    "$HOME_DIR/tools/bin/pip" install -q uv
    UV_PYTHON_INSTALL_DIR=$HOME_DIR/python "$HOME_DIR/tools/bin/uv" venv -q --seed --managed-python --python 3.13 "$LIBS"
  fi
  "$LIBS/bin/python" -m pip install -q --disable-pip-version-check -r "$APP/requirements.txt" \
    || { rm -rf "$LIBS"; stop "المكتبات ما نزلت. الخطأ فوق."; }
fi
chmod -R go=rX "$HOME_DIR"
# الملفات الجديدة تفتح ويه مكتباتها؟ نفحص قبل ما نلمس البوت الشغّال
(cd "$APP" && env -i PATH="$PATH" HOME=/nonexistent BAIT_SECRETS=/dev/null BOT_TOKEN=1:x FOUNDER_ID=1 PYTHONDONTWRITEBYTECODE=1 \
  "$LIBS/bin/python" -c 'from bot.app import build_dispatcher; build_dispatcher()') || stop "هالنسخة بيها خطأ. البوت ما انلمس."
[ -L "$VENV" ] || rm -rf "$VENV"
ln -sfn "$LIBS" "$VENV"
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
    systemctl stop bait 2>/dev/null || true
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
  [ -f "$SOURCE/.env" ] && install -D -m 600 "$SOURCE/.env" "$APP/.env"
  (cd "$APP" && "$VENV/bin/python" main.py setup) || stop "التجهيز ما كمل. ارجع شغّل: sudo bash install.sh"
  rm -f "$APP/.env"
fi
chown root:root "$BAIT_SECRETS"
chmod 600 "$BAIT_SECRETS"

say "التشغيل"
install -m 644 "$APP"/deploy/bait.service "$APP"/deploy/bait-update.service "$APP"/deploy/bait-update.path /etc/systemd/system/
install -m 755 "$APP/deploy/bait" /usr/local/bin/bait
install -d -m 755 /var/lib/bait-update
systemctl daemon-reload
systemctl enable -q bait bait-update.path
systemctl restart bait
systemctl start bait-update.path
RUN=$(systemctl show bait -p InvocationID --value)  # سجل هالتشغيلة بس، مو اللي قبلها
for _ in $(seq 30); do
  sleep 1
  if grep -q "البوت يشتغل" <<<"$(journalctl "_SYSTEMD_INVOCATION_ID=$RUN" --no-pager 2>/dev/null)"; then
    find "$HOME_DIR/libs" -mindepth 1 -maxdepth 1 ! -path "$LIBS" -exec rm -rf {} +  # مكتبات النسخ اللي راحت
    printf '\n\033[1;32m🎉 البوت يشتغل! افتحه بتليگرام ودز /start\033[0m\n'
    if [ -f "$SOURCE/.env" ] && [ "$SOURCE" != "$APP" ]; then
      echo "   ملف $SOURCE/.env بي التوكن وما بعد نحتاجه: احذفه."
    fi
    printf '\n   bait            الأوامر\n   bait logs       السجل\n   bait update     تحديث (أو من البوت: 👑 لوحة المالك)\n'
    printf '   bait settings   تغيير التوكن أو المالك\n\n'
    exit 0
  fi
done
journalctl -u bait -n 25 --no-pager || true
stop "ما اشتغل خلال 30 ثانية. هذا آخر السجل فوق، دزه للمطور."
