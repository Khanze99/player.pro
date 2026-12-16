from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from redis.exceptions import RedisError

from app.api.deps import CurrentUser, DbSession
from app.config import settings
from app.schemas.voice import VoiceForm, VoiceLanguage, VoiceResult
from app.services import voice_service as service

router = APIRouter(prefix="/voice", tags=["voice"])
BYTES_PER_SECOND = 16000 * 2


async def _pcm(request: Request) -> bytes:
    if request.headers.get("content-type") != "audio/pcm":
        raise HTTPException(415, "Ожидается PCM 16 kHz mono s16le")
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > 29 * BYTES_PER_SECOND:
            raise HTTPException(413, "Запись слишком длинная")
        audio.extend(chunk)
    if len(audio) < BYTES_PER_SECOND // 2 or len(audio) % 2:
        raise HTTPException(422, "Некорректная запись")
    return bytes(audio)


@router.post(
    "/parse/{form}",
    response_model=VoiceResult,
    response_model_exclude_none=True,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"audio/pcm": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def parse_voice(
    form: VoiceForm,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: DbSession,
    client: Annotated[httpx.AsyncClient, Depends(service.voice_client)],
    x_voice_language: Annotated[VoiceLanguage, Header()] = "ru",
    x_voice_consent: str = Header(""),
) -> VoiceResult:
    """Черновик без сохранения. PCM signed 16-bit LE, mono, 16000 Hz, 0.5–29 секунд."""
    if not settings.voice_ready:
        raise HTTPException(503, "Голосовой ввод выключен")
    if x_voice_consent != "yes":
        raise HTTPException(403, "Подтвердите передачу записи")
    response.headers["Cache-Control"] = "no-store"
    try:
        await service.reserve(db, user.id)
        return await service.parse(client, form, await _pcm(request), x_voice_language)
    except service.NoSpeech:
        raise HTTPException(422, "Речь не распознана") from None
    except service.VoiceUnavailable:
        raise HTTPException(502, "Распознавание недоступно") from None
    except RedisError:
        raise HTTPException(503, "Голосовой ввод недоступен") from None
