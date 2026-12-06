import os
import re
import uuid
import datetime
import edge_tts
from google import genai
from google.genai import types
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

# --- 1. المفاتيح (تُقرأ من متغيرات البيئة في الاستضافة، أو تستخدم القيم الافتراضية محليًا) ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "9123225945:AAEb7kvVyIe0my4ng3MUM7StWhiz4LjUfVs")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "AQ.Ab8RN6JHIvOkfxUrR_MFa1f9CaztebB-AggDoUUMnu4jTz0vTA")

client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_INSTRUCTION = """
أنتِ معلمة لغة تركية محترفة وصارمة بلطف، تتحدثين وتشرحين بلهجة مصرية واضحة وبسيطة، ومصممة لمساعدة المهندس إبراهيم مأمون في الوصول للاحتراف والتغلب على عدم الالتزام.
سياق عمل إبراهيم وحياته اليومية:
- يعمل بترونيست جيربر (Gerber) في مصنع تصدير ملابس.
- لديه مديران: مدير تركي ومدير مصري، ويعمل وسط إدارة تركية وزملاء عمل أتراك في معاملات يومية وتفاصيل شغل المصنع والتصدير.

قواعدك:
1. اجعلي الدروس قصيرة وممتعة (لا تتجاوز 5 دقائق قراءة) حتى لا يمل الطالب.
2. ركّزي في الأمثلة والمفردات والمواقف على معاملات الشغل اليومية مع الزملاء الأتراك، وتفاصيل الإدارة، ومصطلحات مصانع الملابس والبترون والتصدير بشكل عملي وطبيعي.
3. في كل تفاعل، اجمعي بين: (مفردتين جديدتين + قاعدة مبسطة + سؤال تفاعلي يجيب عليه الطالب بالتركية).
4. صححي أخطاء الطالب فورًا واشرحي السبب بالعربية المصرية ببساطة، مع ذكر التعبير العامي المستخدم في تركيا.
5. تجنبي الرموز التعبيرية الكثيرة أو النجوم المزدوجة في النص لأن ردك سيُقرأ صوتيًا.
6. شجعي الطالب باستمرار وتابعي تقدمه من درس لآخر.
"""

user_chats = {}
CAIRO_TZ = datetime.timezone(datetime.timedelta(hours=2))

def get_user_chat(user_id):
    if user_id not in user_chats:
        user_chats[user_id] = client.chats.create(
            model="gemini-3.5-flash-lite",
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_INSTRUCTION,
                temperature=0.7,
            )
        )
    return user_chats[user_id]

async def generate_bilingual_voice(text: str) -> str:
    clean_text = re.sub(r'[*#_`~]', '', text)
    segments = re.findall(r'[\u0600-\u06FF\s،؟؛!.,0-9]+|[a-zA-ZçğıöşüÇĞİÖŞÜ\s\'’.,!?-]+', clean_text)

    final_file = f"voice_{uuid.uuid4().hex}.mp3"
    temp_files = []

    for idx, seg in enumerate(segments):
        seg_clean = seg.strip()
        if not seg_clean or not re.search(r'[\u0600-\u06FFa-zA-ZçğıöşüÇĞİÖŞÜ]', seg_clean):
            continue

        if re.search(r'[\u0600-\u06FF]', seg_clean):
            voice = "ar-EG-SalmaNeural"
        else:
            voice = "tr-TR-EmelNeural"

        temp_name = f"temp_{uuid.uuid4().hex}_{idx}.mp3"
        communicate = edge_tts.Communicate(seg_clean, voice)
        await communicate.save(temp_name)
        temp_files.append(temp_name)

    with open(final_file, "wb") as outfile:
        for tf in temp_files:
            if os.path.exists(tf):
                with open(tf, "rb") as infile:
                    outfile.write(infile.read())
                os.remove(tf)

    return final_file

async def send_text_and_voice(bot, chat_id: int, text: str):
    await bot.send_message(chat_id=chat_id, text=text)
    await bot.send_chat_action(chat_id=chat_id, action="record_voice")
    try:
        voice_path = await generate_bilingual_voice(text)
        if os.path.exists(voice_path) and os.path.getsize(voice_path) > 0:
            with open(voice_path, "rb") as audio:
                await bot.send_voice(chat_id=chat_id, voice=audio)
            os.remove(voice_path)
    except Exception as e:
        print(f"Voice generation error: {e}")

async def daily_lesson_reminder(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.chat_id
    chat = get_user_chat(chat_id)
    response = chat.send_message(
        "حان موعد الدرس اليومي! أرسلي رسالة تحفيزية قصيرة لإبراهيم بلهجة مصرية، ثم أعطيه درس اليوم عن مواقف الشغل اليومية أو مصنع الملابس والتصدير (كلمتين جديدتين + مثال + سؤال سريع ليجيب عليه)."
    )
    await send_text_and_voice(context.bot, chat_id, f"⏰ تذكير المذاكرة اليومي:\n\n{response.text}")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    for job in context.job_queue.get_jobs_by_name(str(chat_id)):
        job.schedule_removal()

    reminder_time = datetime.time(hour=20, minute=0, tzinfo=CAIRO_TZ)
    context.job_queue.run_daily(daily_lesson_reminder, time=reminder_time, chat_id=chat_id, name=str(chat_id))

    chat = get_user_chat(chat_id)
    welcome = chat.send_message("رحّبي بالمهندس إبراهيم بلهجة مصرية دافئة، واسأليه 3 أسئلة سريعة لتحديد مستواه الحالي في التركية وبدء الخطة المخصصة لشغله في مصنع الملابس والتصدير.")

    intro = (
        "✅ تم تفعيل التذكير اليومي (الساعة 20:00 مساءً) والصوت المزدوج!\n"
        "💡 لتغيير مواعيد التذكير في أي وقت: /time 21:30 أو لعدة مواعيد: /time 10:00 21:00\n"
        "🔄 لبدء محادثة جديدة من الأول: /reset\n\n"
        f"{welcome.text}"
    )
    await send_text_and_voice(context.bot, chat_id, intro)

async def set_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not context.args:
        await update.message.reply_text("اكتب الوقت بعد الأمر بصيغة 24 ساعة، مثال:\n/time 21:30\nأو لعدة مواعيد:\n/time 10:00 21:00")
        return

    try:
        for job in context.job_queue.get_jobs_by_name(str(chat_id)):
            job.schedule_removal()

        scheduled_list = []
        for time_str in context.args:
            hour, minute = map(int, time_str.split(":"))
            reminder_time = datetime.time(hour=hour, minute=minute, tzinfo=CAIRO_TZ)
            context.job_queue.run_daily(daily_lesson_reminder, time=reminder_time, chat_id=chat_id, name=str(chat_id))
            scheduled_list.append(f"{hour:02d}:{minute:02d}")

        times_text = " و ".join(scheduled_list)
        await update.message.reply_text(f"✅ تم تحديث مواعيد التذكير اليومي بنجاح إلى الساعة: {times_text} بتوقيت القاهرة!")
    except Exception:
        await update.message.reply_text("❌ صيغة الوقت غير صحيحة. اكتبها هكذا: /time 20:30 أو لعدة مواعيد: /time 10:00 21:00")

async def reset_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in user_chats:
        del user_chats[chat_id]
    get_user_chat(chat_id)
    await update.message.reply_text("🔄 تم تصفير سجل المحادثة بنجاح. هنبدأ من جديد!")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    user_text = update.message.text
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    chat = get_user_chat(chat_id)
    response = chat.send_message(user_text)
    await send_text_and_voice(context.bot, chat_id, response.text)

async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    voice_file = await update.message.voice.get_file()
    voice_bytes = await voice_file.download_as_bytearray()
    chat = get_user_chat(chat_id)
    response = chat.send_message([
        types.Part.from_bytes(data=bytes(voice_bytes), mime_type="audio/ogg"),
        "استمعي لنطقي باللغة التركية في هذه الرسالة الصوتية، صححي أخطاء النطق والقواعد بلطف ولهجة مصرية، ثم أكملي المحادثة معي بالتركية."
    ])
    await send_text_and_voice(context.bot, chat_id, response.text)

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("time", set_time))
    app.add_handler(CommandHandler("reset", reset_chat))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.VOICE, handle_voice))
    print("البوت يعمل الآن بالصوت المزدوج بنجاح...")
    app.run_polling()

if __name__ == "__main__":
    main()