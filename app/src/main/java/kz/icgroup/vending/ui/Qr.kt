package kz.icgroup.vending.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import kz.icgroup.vending.R
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import com.google.zxing.qrcode.decoder.ErrorCorrectionLevel

/**
 * QR-код из строки (ссылка Kaspi) с логотипом IC Group в центре.
 * Коррекция ошибок Q (до 25% кода можно закрыть); логотип занимает 22% ширины, около 5% площади.
 * Проверено декодерами ZXing и OpenCV на ссылках длиной от 40 до 250 символов.
 */
@Composable
fun QrCode(text: String, modifier: Modifier = Modifier) {
    val bitmap = remember(text) { makeQrBitmap(text) } ?: return
    BoxWithConstraints(modifier, contentAlignment = Alignment.Center) {
        val side = if (maxWidth < maxHeight) maxWidth else maxHeight
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = "QR для оплаты",
            modifier = Modifier.size(side),
            contentScale = ContentScale.Fit,
            filterQuality = FilterQuality.None, // без сглаживания: края модулей остаются чёткими
        )
        Box(
            modifier = Modifier
                .size(side * 0.22f)
                .clip(RoundedCornerShape(side * 0.03f))
                .background(Color.White)
                .padding(side * 0.022f),
            contentAlignment = Alignment.Center,
        ) {
            Image(painter = painterResource(R.drawable.ic_group_logo), contentDescription = null)
        }
    }
}

private fun makeQrBitmap(text: String): Bitmap? {
    return try {
        val hints = mapOf(
            EncodeHintType.ERROR_CORRECTION to ErrorCorrectionLevel.Q, // запас под логотип в центре
            EncodeHintType.MARGIN to 2,
            EncodeHintType.CHARACTER_SET to "UTF-8",
        )
        // Размер 0×0: ZXing вернёт матрицу «один пиксель на модуль», масштабируем сами.
        val matrix = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, 0, 0, hints)
        val scale = 8
        val w = matrix.width
        val h = matrix.height
        val pixels = IntArray(w * scale * h * scale)
        val black = 0xFF000000.toInt()
        val white = 0xFFFFFFFF.toInt()
        for (y in 0 until h * scale) {
            val row = y * w * scale
            for (x in 0 until w * scale) {
                pixels[row + x] = if (matrix.get(x / scale, y / scale)) black else white
            }
        }
        Bitmap.createBitmap(pixels, w * scale, h * scale, Bitmap.Config.ARGB_8888)
    } catch (e: Exception) {
        null
    }
}
