"""Фото товаров: приём, приведение к одному виду, хранение на диске."""
import io
import os
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings

MAX_UPLOAD = 15 * 1024 * 1024  # байт
MAX_SIDE = 800  # пикселей: автомату больше не нужно, а файл получается лёгким
URL_PREFIX = "/media/"


class ImageError(Exception):
    pass


def media_dir() -> str:
    os.makedirs(settings.media_dir, exist_ok=True)
    return settings.media_dir


def save_product_image(data: bytes) -> str:
    """Сохраняет фото как JPEG до 800 px и возвращает его адрес вида /media/<имя>.jpg.

    Фото с телефона поворачиваем по EXIF: Android на автомате этот флаг не читает
    и показал бы снимок боком. Прозрачный фон (PNG) заливаем белым."""
    if not data:
        raise ImageError("Файл пустой")
    if len(data) > MAX_UPLOAD:
        raise ImageError("Файл больше 15 МБ")
    try:
        with Image.open(io.BytesIO(data)) as src:
            src.load()
            im = ImageOps.exif_transpose(src)
            if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, (255, 255, 255))
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            else:
                im = im.convert("RGB")
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            name = uuid.uuid4().hex + ".jpg"
            im.save(os.path.join(media_dir(), name), "JPEG", quality=85, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as e:
        raise ImageError("Это не картинка или такой формат не поддерживается (нужен JPG, PNG или WEBP)") from e
    return URL_PREFIX + name


def delete_local(url: str | None) -> None:
    """Удаляет файл, если ссылка ведёт на наш /media. Чужие ссылки не трогаем."""
    if not url or not url.startswith(URL_PREFIX):
        return
    name = url[len(URL_PREFIX):]
    if not name or "/" in name or "\\" in name or ".." in name:
        return
    try:
        os.remove(os.path.join(media_dir(), name))
    except FileNotFoundError:
        pass


def absolute(url: str | None, base_url: str) -> str | None:
    """/media/x.jpg → http://<адрес, по которому пришёл автомат>/media/x.jpg"""
    if url and url.startswith("/"):
        return base_url.rstrip("/") + url
    return url
