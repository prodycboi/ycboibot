import asyncio
import os
import sys
import logging
import re
import aiohttp
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
import yt_dlp

# --- 1. НАСТРОЙКИ ---
TOKEN = "8743434759:AAHHfaTFRk_eOqOpgL5f50HD2xyQmIFO-kI"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- 2. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---

def clean_filename(name):
    """Очистка имени файла от запрещенных символов"""
    return re.sub(r'[\\/*?:"<>|]', "", name)

async def fetch_deezer(endpoint, params=None):
    """Запросы к Deezer API"""
    url = f"https://api.deezer.com/{endpoint}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            async with session.get(url, params=params) as resp:
                if resp.status == 200:
                    return await resp.json()
    except Exception as e:
        logging.error(f"Deezer API error: {e}")
        return None

# --- 3. ЯДРО ЗАГРУЗКИ (download_and_send) ---

async def download_and_send(chat_id, track_id, artist_name, track_title):
    """Поиск на YouTube -> Загрузка -> Отправка в Telegram"""
    search_term = f"{artist_name} {track_title}"
    status_msg = await bot.send_message(chat_id, f"<code>[SYSTEM] Поиск: {search_term}...</code>", parse_mode="HTML")
    
    file_id = f"dl_{track_id}"
    ydl_opts = {
        'format': 'bestaudio/best',
        'default_search': 'ytsearch1',
        'nocheckcertificate': True, 
        'ignoreerrors': True,
        'no_warnings': True,
        'quiet': True,
        'extract_flat': False,
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '320',
        },
        {'key': 'EmbedThumbnail'}, 
        {'key': 'FFmpegMetadata'}],
        'outtmpl': f'{file_id}.%(ext)s', 
        'noplaylist': True
    }
    
    try:
        loop = asyncio.get_event_loop()
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # Ищем строго официальное аудио
            search_query = f"{search_term} Official Audio"
            await loop.run_in_executor(None, lambda: ydl.extract_info(f"ytsearch1:{search_query}", download=True))
        
        file_path = f"{file_id}.mp3"
        if os.path.exists(file_path):
            final_name = f"{clean_filename(search_term)}.mp3"
            os.rename(file_path, final_name)
            
            # Твоя ссылка в подписи
            caption_text = f"<b>✅ {artist_name}</b> — <i>{track_title}</i>\n\n🎧 <b>🤖 Bot:</b> @ycboibot"
            
            await bot.send_audio(
                chat_id, 
                audio=types.FSInputFile(final_name), 
                caption=caption_text, 
                parse_mode="HTML"
            )
            
            os.remove(final_name)
            await status_msg.delete()
            
    except Exception as e:
        logging.error(f"Download error: {e}")
        await status_msg.edit_text(f"<code>[ERROR] Не удалось загрузить: {track_title}</code>", parse_mode="HTML")

# --- 4. КОМАНДЫ (МЕНЮ) ---

@dp.message(Command("start"))
@dp.message(F.text == "🔎 Search Music")
async def cmd_start(message: types.Message):
    kb = ReplyKeyboardBuilder().button(text="🔎 Search Music").as_markup(resize_keyboard=True)
    builder = InlineKeyboardBuilder()
    builder.row(types.InlineKeyboardButton(text="🎵 Tracks", switch_inline_query_current_chat=".tra "))
    builder.button(text="💿 Albums", switch_inline_query_current_chat=".alb ")
    
    await message.answer("<b>𝕄𝕌𝕊𝕀ℂ 𝕊𝕋𝔸𝕊ℍ</b>", reply_markup=kb, parse_mode="HTML")
    await message.answer("<code>Выберите режим поиска:</code>", reply_markup=builder.as_markup(), parse_mode="HTML")

@dp.message(Command("stop"))
async def cmd_stop(message: types.Message):
    await message.answer("🛑 <b>БОТ ВЫКЛЮЧЕН.</b>\nВсе текущие загрузки прерваны.", parse_mode="HTML")
    os._exit(0)

# --- 5. ОБРАБОТЧИКИ НАЖАТИЙ (CALLBACKS) ---

@dp.callback_query(F.data.startswith("id_"))
async def download_call(callback: types.CallbackQuery):
    await callback.answer("🔄 Подключение к серверу...")
    track_id = callback.data.replace("id_", "")
    track_data = await fetch_deezer(f"track/{track_id}")
    if track_data:
        await download_and_send(callback.from_user.id, track_id, track_data['artist']['name'], track_data['title'])

@dp.callback_query(F.data.startswith("list_alb_"))
async def list_album_tracks(callback: types.CallbackQuery):
    await callback.answer("⏳ Собираю список песен...")
    alb_id = callback.data.replace("list_alb_", "")
    data = await fetch_deezer(f"album/{alb_id}/tracks")
    
    if not data or 'data' not in data:
        return await bot.send_message(callback.from_user.id, "<code>[ERROR] Ошибка альбома.</code>", parse_mode="HTML")

    builder = InlineKeyboardBuilder()
    text = f"<b>💽 ТРЕКЛИСТ:</b>\n<code>────────────────────</code>\n"
    
    for track in data['data'][:25]:
        text += f"▪️ {track['title']}\n"
        builder.button(text=f"▶️ {track['title']}", callback_data=f"id_{track['id']}")
    
    builder.adjust(1)
    await bot.send_message(callback.from_user.id, text, reply_markup=builder.as_markup(), parse_mode="HTML")

# --- 6. ИНЛАЙН РЕЖИМ ---

@dp.inline_query()
async def universal_inline_handler(inline_query: types.InlineQuery):
    query = inline_query.query.strip()
    if not query: return
    results = []

    if query.startswith(".alb"):
        clean_q = query.replace(".alb", "").strip()
        data = await fetch_deezer("search/album", {"q": clean_q, "limit": 10})
        if data:
            for alb in data.get('data', []):
                results.append(types.InlineQueryResultArticle(
                    id=f"alb_{alb['id']}",
                    title=f"💿 {alb['title']}",
                    description=f"Album • {alb['artist']['name']}",
                    thumbnail_url=alb['cover_medium'],
                    input_message_content=types.InputTextMessageContent(
                        message_text=f"💿 <b>АЛЬБОМ:</b> <code>{alb['title']}</code>\n👤 <b>АРТИСТ:</b> <code>{alb['artist']['name']}</code>", 
                        parse_mode="HTML"),
                    reply_markup=InlineKeyboardBuilder().button(text="📂 Open Tracklist", callback_data=f"list_alb_{alb['id']}").as_markup()
                ))
    else:
        clean_q = query.replace(".tra", "").strip()
        data = await fetch_deezer("search", {"q": clean_q, "limit": 15})
        if data:
            for track in data.get('data', []):
                results.append(types.InlineQueryResultArticle(
                    id=f"tr_{track['id']}",
                    title=track['title'],
                    description=f"🎵 {track['artist']['name']}",
                    thumbnail_url=track['album']['cover_medium'],
                    input_message_content=types.InputTextMessageContent(
                        message_text=f"📡 <code>PREPARING: {track['artist']['name']} - {track['title']}</code>", 
                        parse_mode="HTML")
                ))
    
    await inline_query.answer(results, cache_time=5)

@dp.chosen_inline_result()
async def chosen_result_handler(chosen_result: types.ChosenInlineResult):
    """Авто-скачивание при клике на трек в инлайне"""
    if chosen_result.result_id.startswith("tr_"):
        track_id = chosen_result.result_id.replace("tr_", "")
        track_data = await fetch_deezer(f"track/{track_id}")
        if track_data:
            await download_and_send(chosen_result.from_user.id, track_id, track_data['artist']['name'], track_data['title'])

# --- 7. ЗАПУСК ---

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())