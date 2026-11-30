package kz.icgroup.vending.ui.theme

import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

// Цвета IC Group (сняты с логотипа). Днём и ночью одинаковые.
val IcGreen = Color(0xFF8DC73F)
val IcGreenDark = Color(0xFF6FA52B)
val IcBlue = Color(0xFF7684A7)
val IcBlueDark = Color(0xFF4F5B7A)
val IcRed = Color(0xFFE3242C)
val KaspiRed = Color(0xFFF14635)

/** Цвета, которые меняются между дневной и ночной темой. */
@Immutable
data class IcPalette(
    val background: Color,
    val surface: Color,
    val line: Color,
    val text: Color,
    val textSoft: Color,
    val price: Color,
    val chip: Color,
    val amberBg: Color,
    val amber: Color,
    /** Заливка главной кнопки и текст на ней. */
    val button: Color,
    val onButton: Color,
    val blueInk: Color,
    /** Полупрозрачная пелена поверх содержимого. */
    val shade: Color,
    val isNight: Boolean,
)

val DayPalette = IcPalette(
    background = Color(0xFFF4F6F9),
    surface = Color(0xFFFFFFFF),
    line = Color(0xFFE1E5EC),
    text = Color(0xFF262C3A),
    textSoft = Color(0xFF6B7385),
    price = Color(0xFF5E8F24),
    chip = Color(0xFFEEF1F5),
    amberBg = Color(0xFFFFF1D6),
    amber = Color(0xFF8A5A00),
    button = Color(0xFF4E7A1C),
    onButton = Color(0xFFFFFFFF),
    blueInk = Color(0xFF4F5B7A),
    shade = Color(0xB8FFFFFF),
    isNight = false,
)

val NightPalette = IcPalette(
    background = Color(0xFF0F1218),
    surface = Color(0xFF181C24),
    line = Color(0xFF272C37),
    text = Color(0xFFE9ECF2),
    textSoft = Color(0xFF98A1B3),
    price = Color(0xFFA6D86A),
    chip = Color(0xFF232833),
    amberBg = Color(0xFF3A2E12),
    amber = Color(0xFFF2C46B),
    button = Color(0xFF8DC73F),
    onButton = Color(0xFF10140B),
    blueInk = Color(0xFFB4BED6),
    shade = Color(0xC70F1218),
    isNight = true,
)

val LocalIcPalette = staticCompositionLocalOf { DayPalette }

/** Текущая палитра: Ic.colors.price и т.д. */
object Ic {
    val colors: IcPalette
        @Composable @ReadOnlyComposable get() = LocalIcPalette.current
}

// Короткие имена для частых цветов (меняются вместе с темой).
val IcBackground: Color
    @Composable @ReadOnlyComposable get() = LocalIcPalette.current.background
val IcSurface: Color
    @Composable @ReadOnlyComposable get() = LocalIcPalette.current.surface
val IcLine: Color
    @Composable @ReadOnlyComposable get() = LocalIcPalette.current.line
val IcText: Color
    @Composable @ReadOnlyComposable get() = LocalIcPalette.current.text
val IcTextSoft: Color
    @Composable @ReadOnlyComposable get() = LocalIcPalette.current.textSoft
