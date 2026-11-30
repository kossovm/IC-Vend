package kz.icgroup.vending.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kz.icgroup.vending.ui.theme.Ic
import kz.icgroup.vending.ui.theme.IcBlue
import kz.icgroup.vending.ui.theme.IcRed

/** 1500 → «1 500 ₸» */
fun money(amount: Int): String =
    amount.toString().reversed().chunked(3).joinToString(" ").reversed() + " ₸"

fun twoDigits(n: Int): String = n.toString().padStart(2, '0')

/** Красный кружок с номером, как наклейка на полке шкафа. */
@Composable
fun CellBadge(number: Int, size: Dp = 36.dp) {
    Box(
        modifier = Modifier.size(size).clip(CircleShape).background(IcRed),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = twoDigits(number),
            color = Color.White,
            fontWeight = FontWeight.Bold,
            fontSize = (size.value * 0.42f).sp,
        )
    }
}

/** Фото товара из админки; если его нет — крупный номер ячейки. */
@Composable
fun ProductPhoto(
    number: Int,
    url: String?,
    modifier: Modifier = Modifier,
    badge: Dp? = 32.dp,
    shape: Shape = RoundedCornerShape(14.dp),
) {
    Box(modifier.clip(shape).background(Ic.colors.chip), contentAlignment = Alignment.Center) {
        RemoteImage(url = url, modifier = Modifier.fillMaxSize()) {
            Text(twoDigits(number), color = IcBlue, fontSize = 34.sp, fontWeight = FontWeight.Bold)
        }
        if (badge != null) Box(Modifier.align(Alignment.TopStart).padding(6.dp)) { CellBadge(number, badge) }
    }
}

/** Большая кнопка экрана покупателя. primary — зелёная заливка. */
@Composable
fun BigButton(
    text: String,
    primary: Boolean,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    loading: Boolean = false,
    onClick: () -> Unit,
) {
    val c = Ic.colors
    val shape = RoundedCornerShape(16.dp)
    Box(
        modifier = modifier
            .fillMaxWidth()
            .height(64.dp)
            .alpha(if (enabled) 1f else 0.5f)
            .clip(shape)
            .background(if (primary) c.button else c.surface)
            .border(1.5.dp, if (primary) c.button else c.line, shape)
            .clickable(enabled = enabled && !loading, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        if (loading) {
            CircularProgressIndicator(color = if (primary) c.onButton else c.blueInk, modifier = Modifier.size(28.dp), strokeWidth = 3.dp)
        } else {
            Text(text, color = if (primary) c.onButton else c.blueInk, fontSize = 20.sp, fontWeight = FontWeight.Medium)
        }
    }
}
