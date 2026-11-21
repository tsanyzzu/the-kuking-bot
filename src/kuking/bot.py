import asyncio
import logging
from typing import Any
import asyncpg
from aiogram import Router, types, F
from aiogram.filters import CommandStart, Command
from aiogram.enums import ChatAction
from langchain_core.messages import HumanMessage

from kuking.db import get_user_pantry

logger = logging.getLogger(__name__)

router = Router(name="kuking_bot_router")

START_HELP_TEXT = (
    "*Halo! Saya Kuking, Asisten Dapur & Belanja Anda.*\n\n"
    "Berikut beberapa hal yang bisa saya bantu:\n\n"
    "*Pencatatan Belanja:*\n"
    "Kirim daftar belanjaan pasar/supermarket Anda dalam kalimat santai.\n"
    "_Contoh: \"Tadi beli dada ayam 25rb setengah kilo, tempe 5rb, sama sawi 3rb\"_\n"
    "Bahan makanan akan otomatis dicatat ke isi kulkas Anda!\n\n"
    "*Cek Kulkas (Pantry):*\n"
    "Tanyakan bahan apa yang tersedia, atau ketik /pantry.\n"
    "_Contoh: \"Di kulkas ada bahan apa aja?\"_\n\n"
    "*Rekomendasi Resep:*\n"
    "Minta ide masakan dari bahan yang ada di kulkas Anda.\n"
    "_Contoh: \"Kasih ide masakan berkuah dari bahan di kulkas tadi dong\"_\n"
)

@router.message(CommandStart())
async def handle_start(message: types.Message):
    await message.answer(START_HELP_TEXT, parse_mode="Markdown")

@router.message(Command("help"))
async def handle_help(message: types.Message):
    await message.answer(START_HELP_TEXT, parse_mode="Markdown")

async def _send_markdown_safe(message: types.Message, text: str) -> None:
    """Mengirim pesan Markdown dengan fallback plain text jika parsing gagal."""
    try:
        await message.answer(text, parse_mode="Markdown")
    except Exception:
        await message.answer(text)

@router.message(Command("pantry"))
async def handle_pantry_command(message: types.Message, pool: asyncpg.Pool):
    user_id = message.from_user.id if message.from_user else message.chat.id
    try:
        await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    except Exception as e:
        logger.warning(f"Gagal mengirim chat action typing: {e}")

    try:
        pantry = await asyncio.wait_for(get_user_pantry(pool, user_id), timeout=15.0)
        if not pantry:
            msg = "Kulkas Anda masih kosong. Bahan akan otomatis tersimpan saat Anda mencatat belanjaan pangan."
        else:
            items = "\n".join([f"• {item.title()}" for item in pantry])
            msg = f"*Daftar Bahan di Kulkas Anda:*\n\n{items}\n\nIngin saya buatkan resep dari bahan-bahan ini?"
        await _send_markdown_safe(message, msg)
    except asyncio.TimeoutError:
        logger.error(f"Timeout saat mengambil data pantry user {user_id}")
        await _send_markdown_safe(
            message,
            "*Maaf, koneksi database memakan waktu terlalu lama.*\nSilakan coba beberapa saat lagi.",
        )
    except Exception as e:
        logger.exception(f"Error saat mengambil data pantry user {user_id}: {e}")
        await _send_markdown_safe(
            message,
            "*Maaf, terjadi kendala saat memproses permintaan Anda.*\nSilakan coba beberapa saat lagi.",
        )

@router.message(F.text)
async def handle_user_text(message: types.Message, agent: Any):
    user_id = message.from_user.id if message.from_user else message.chat.id
    user_text = message.text.strip() if message.text else ""
    if not user_text:
        return
    await process_user_query(message, agent, user_text, user_id)

async def process_user_query(message: types.Message, agent: Any, user_query: str, user_id: int):
    try:
        await message.bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
    except Exception as e:
        logger.warning(f"Gagal mengirim chat action typing: {e}")

    try:
        config = {"configurable": {"thread_id": str(user_id)}}
        result = await asyncio.wait_for(
            agent.ainvoke(
                {
                    "messages": [HumanMessage(content=user_query)],
                    "telegram_user_id": user_id,
                },
                config=config,
            ),
            timeout=45.0,
        )

        bot_reply = result["messages"][-1].content
        await _send_markdown_safe(message, bot_reply)

    except asyncio.TimeoutError:
        logger.error(f"Timeout (>45s) saat memproses query dari user {user_id}")
        await _send_markdown_safe(
            message,
            "⏳ *Maaf, permintaan Anda memakan waktu terlalu lama.*\nSilakan coba beberapa saat lagi.",
        )
    except Exception as e:
        logger.exception(f"Error saat memproses query dari user {user_id}: {e}")
        await _send_markdown_safe(
            message,
            "⚠️ *Maaf, terjadi kendala saat memproses permintaan Anda.*\n"
            "Silakan coba beberapa saat lagi.",
        )