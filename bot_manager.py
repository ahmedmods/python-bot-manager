import os
import sys
import asyncio
import subprocess
import threading
import queue
import uuid
from datetime import datetime
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from telegram.constants import ParseMode

# ========== الإعدادات ==========
# تم إبقاء التوكن كما هو في الملف المرفق من المستخدم
TOKEN = "8899125634:AAEN1d2YPcojaqhYPf5vyn9uN6VTemcg_ow"
SCRIPTS_FOLDER = "scripts"

# إنشاء مجلد السكريبتات
os.makedirs(SCRIPTS_FOLDER, exist_ok=True)

# ========== قاموس لتخزين العمليات ==========
running_scripts = {}

class ScriptProcess:
    def __init__(self, process, script_name, chat_id):
        self.process = process
        self.script_name = script_name
        self.chat_id = chat_id
        self.start_time = datetime.now()
        self.output_queue = queue.Queue()
        self.is_running = True
        
        # بدء قراءة المخرجات
        thread = threading.Thread(target=self.read_output, daemon=True)
        thread.start()
    
    def read_output(self):
        """قراءة المخرجات من العملية"""
        try:
            for line in iter(self.process.stdout.readline, ''):
                if line:
                    self.output_queue.put(line.strip())
            self.process.stdout.close()
            self.process.wait()
        except:
            pass
        finally:
            self.is_running = False
    
    def stop(self):
        """إيقاف العملية"""
        try:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except:
                self.process.kill()
            self.is_running = False
            return True
        except:
            return False

# ========== دوال الأزرار ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """بداية البوت"""
    keyboard = [
        [InlineKeyboardButton("📤 رفع ملف بايثون", callback_data='upload')],
        [InlineKeyboardButton("📂 عرض الملفات", callback_data='list')],
        [InlineKeyboardButton("▶️ تشغيل ملف", callback_data='run')],
        [InlineKeyboardButton("⏹ إيقاف التشغيل", callback_data='stop')],
        [InlineKeyboardButton("📊 حالة التشغيل", callback_data='status')],
        [InlineKeyboardButton("📤 عرض المخرجات", callback_data='output')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "🤖 **بوت تشغيل بايثون**\n\n"
        "ارفع ملف بايثون وشغله بضغطة زر!\n"
        "اختر من الأزرار أدناه:",
        reply_markup=reply_markup,
        parse_mode=ParseMode.MARKDOWN
    )

# ========== معالج الأزرار ==========
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """معالجة جميع الأزرار"""
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    data = query.data
    
    if data == 'upload':
        await query.message.reply_text(
            "📤 **أرسل ملف بايثون (.py) الآن**\n\n"
            "سأستقبل الملف وأجهزه للتشغيل"
        )
    
    elif data == 'list':
        await show_files(update, context)
    
    elif data == 'run':
        await show_run_menu(update, context)
    
    elif data == 'stop':
        await stop_script(update, context)
    
    elif data == 'status':
        await show_status(update, context)
    
    elif data == 'output':
        await show_output(update, context)
    
    elif data.startswith('run_'):
        script_name = data[4:]
        await run_script(update, context, script_name)
    
    elif data == 'back':
        # استخدام دالة بديلة لتجنب مشاكل update.message في CallbackQuery
        keyboard = [
            [InlineKeyboardButton("📤 رفع ملف بايثون", callback_data='upload')],
            [InlineKeyboardButton("📂 عرض الملفات", callback_data='list')],
            [InlineKeyboardButton("▶️ تشغيل ملف", callback_data='run')],
            [InlineKeyboardButton("⏹ إيقاف التشغيل", callback_data='stop')],
            [InlineKeyboardButton("📊 حالة التشغيل", callback_data='status')],
            [InlineKeyboardButton("📤 عرض المخرجات", callback_data='output')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "🤖 **بوت تشغيل بايثون**\n\n"
            "ارفع ملف بايثون وشغله بضغطة زر!\n"
            "اختر من الأزرار أدناه:",
            reply_markup=reply_markup,
            parse_mode=ParseMode.MARKDOWN
        )

# ========== دوال العرض ==========
async def show_files(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض الملفات المرفوعة"""
    query = update.callback_query
    user_id = update.effective_user.id
    user_folder = Path(SCRIPTS_FOLDER) / str(user_id)
    
    if not user_folder.exists() or not any(user_folder.glob("*.py")):
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "📂 **لا توجد ملفات**\n\nارفع ملف بايثون أولاً",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
        return
    
    files = list(user_folder.glob("*.py"))
    message = "📂 **ملفاتك:**\n\n"
    
    for i, file in enumerate(files, 1):
        original_name = file.name.split('_', 1)[1] if '_' in file.name else file.name
        size = file.stat().st_size / 1024
        message += f"{i}. `{original_name}` ({size:.1f}KB)\n"
    
    keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
    await query.edit_message_text(
        message,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

async def show_run_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض قائمة التشغيل"""
    query = update.callback_query
    user_id = update.effective_user.id
    user_folder = Path(SCRIPTS_FOLDER) / str(user_id)
    
    if not user_folder.exists():
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "❌ لا توجد ملفات للتشغيل",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    files = list(user_folder.glob("*.py"))
    if not files:
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "❌ لا توجد ملفات بايثون",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    keyboard = []
    for file in files:
        display_name = file.name.split('_', 1)[1] if '_' in file.name else file.name
        keyboard.append([InlineKeyboardButton(f"▶️ {display_name}", callback_data=f"run_{file.name}")])
    
    keyboard.append([InlineKeyboardButton("🔙 رجوع", callback_data='back')])
    
    await query.edit_message_text(
        "**اختر ملف للتشغيل:**",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

async def show_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض حالة التشغيل"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if user_id not in running_scripts:
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "ℹ️ **لا توجد عملية قيد التشغيل**",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
        return
    
    script = running_scripts[user_id]
    duration = datetime.now() - script.start_time
    hours = duration.seconds // 3600
    minutes = (duration.seconds % 3600) // 60
    seconds = duration.seconds % 60
    
    status_text = f"""
🔄 **حالة التشغيل:**

📄 **الملف:** `{script.script_name}`
⚡ **الحالة:** {"✅ يعمل" if script.is_running else "⏸ متوقف"}
⏱ **المدة:** {hours:02d}:{minutes:02d}:{seconds:02d}
🕐 **بدء:** {script.start_time.strftime('%H:%M:%S')}
"""
    
    keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
    await query.edit_message_text(
        status_text,
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

async def show_output(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """عرض المخرجات"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if user_id not in running_scripts:
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "ℹ️ لا توجد عملية قيد التشغيل",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    script = running_scripts[user_id]
    outputs = []
    
    while not script.output_queue.empty():
        try:
            line = script.output_queue.get_nowait()
            outputs.append(line)
        except:
            break
    
    if not outputs:
        keyboard = [[InlineKeyboardButton("🔄 تحديث", callback_data='output'),
                    InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "ℹ️ لا توجد مخرجات جديدة",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    output_text = "\n".join(outputs[-20:])  # آخر 20 سطر
    if len(output_text) > 3000:
        output_text = output_text[-3000:]
    
    keyboard = [[InlineKeyboardButton("🔄 تحديث", callback_data='output'),
                InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
    
    await query.edit_message_text(
        f"📤 **المخرجات:**\n```\n{output_text}\n```",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

# ========== دوال التشغيل ==========
async def run_script(update: Update, context: ContextTypes.DEFAULT_TYPE, filename):
    """تشغيل سكريبت"""
    query = update.callback_query
    user_id = update.effective_user.id
    user_folder = Path(SCRIPTS_FOLDER) / str(user_id)
    script_path = user_folder / filename
    
    if not script_path.exists():
        await query.edit_message_text("❌ الملف غير موجود")
        return
    
    # إيقاف أي عملية سابقة
    if user_id in running_scripts:
        running_scripts[user_id].stop()
        del running_scripts[user_id]
    
    # تشغيل العملية الجديدة
    try:
        process = subprocess.Popen(
            [sys.executable, str(script_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True
        )
        
        display_name = filename.split('_', 1)[1] if '_' in filename else filename
        running_scripts[user_id] = ScriptProcess(process, display_name, query.message.chat_id)
        
        keyboard = [
            [InlineKeyboardButton("📊 حالة", callback_data='status'),
             InlineKeyboardButton("📤 مخرجات", callback_data='output')],
            [InlineKeyboardButton("⏹ إيقاف", callback_data='stop'),
             InlineKeyboardButton("🔙 رجوع", callback_data='back')]
        ]
        
        await query.edit_message_text(
            f"✅ **تم تشغيل:** `{display_name}`\n\n"
            f"⚡ يعمل في الخلفية\n"
            f"استخدم الأزرار للمتابعة",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
        
    except Exception as e:
        await query.edit_message_text(f"❌ خطأ في التشغيل: {str(e)}")

async def stop_script(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """إيقاف التشغيل"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if user_id not in running_scripts:
        keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
        await query.edit_message_text(
            "ℹ️ لا توجد عملية للتوقيف",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        return
    
    script = running_scripts[user_id]
    script.stop()
    del running_scripts[user_id]
    
    keyboard = [[InlineKeyboardButton("🔙 رجوع", callback_data='back')]]
    await query.edit_message_text(
        "✅ **تم إيقاف التشغيل**",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode=ParseMode.MARKDOWN
    )

# ========== استقبال الملفات ==========
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """استقبال الملفات المرفوعة"""
    document = update.message.document
    user_id = update.effective_user.id
    
    # التحقق من نوع الملف
    if not document.file_name.endswith('.py'):
        await update.message.reply_text("❌ **يرجى إرسال ملفات بايثون فقط (.py)**")
        return
    
    try:
        # إنشاء مجلد المستخدم
        user_folder = Path(SCRIPTS_FOLDER) / str(user_id)
        user_folder.mkdir(exist_ok=True)
        
        # تحميل الملف
        msg = await update.message.reply_text("⏳ جاري استلام الملف...")
        
        file = await context.bot.get_file(document.file_id)
        unique_name = f"{uuid.uuid4().hex[:8]}_{document.file_name}"
        filepath = user_folder / unique_name
        
        await file.download_to_drive(str(filepath))
        
        # تأكيد الاستلام
        file_size = os.path.getsize(str(filepath)) / 1024
        
        keyboard = [
            [InlineKeyboardButton("▶️ تشغيل الآن", callback_data=f"run_{unique_name}")],
            [InlineKeyboardButton("📂 عرض الملفات", callback_data='list'),
             InlineKeyboardButton("🔙 رجوع", callback_data='back')]
        ]
        
        await msg.edit_text(
            f"✅ **تم رفع الملف بنجاح!**\n\n"
            f"📄 **الاسم:** `{document.file_name}`\n"
            f"💾 **الحجم:** {file_size:.1f} KB\n\n"
            f"اختر من الأزرار أدناه:",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
        
    except Exception as e:
        await update.message.reply_text(f"❌ **خطأ:** {str(e)}")

# ========== التشغيل الرئيسي ==========
def main():
    print("=" * 50)
    print("🤖 بوت تشغيل بايثون")
    print("=" * 50)
    
    # إنشاء التطبيق
    app = Application.builder().token(TOKEN).build()
    
    # إضافة المعالجات
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.add_handler(CallbackQueryHandler(button_handler))
    
    print("✅ البوت يعمل الآن...")
    app.run_polling()

if __name__ == '__main__':
    main()
