package kz.icgroup.vending.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color

private val LightColors = lightColorScheme(
    primary = DayPalette.button,
    onPrimary = DayPalette.onButton,
    secondary = IcBlue,
    onSecondary = Color.White,
    error = IcRed,
    onError = Color.White,
    background = DayPalette.background,
    onBackground = DayPalette.text,
    surface = DayPalette.surface,
    onSurface = DayPalette.text,
    surfaceVariant = DayPalette.chip,
    onSurfaceVariant = DayPalette.textSoft,
    outline = DayPalette.line,
)

private val DarkColors = darkColorScheme(
    primary = NightPalette.button,
    onPrimary = NightPalette.onButton,
    secondary = IcBlue,
    onSecondary = Color.White,
    error = IcRed,
    onError = Color.White,
    background = NightPalette.background,
    onBackground = NightPalette.text,
    surface = NightPalette.surface,
    onSurface = NightPalette.text,
    surfaceVariant = NightPalette.chip,
    onSurfaceVariant = NightPalette.textSoft,
    outline = NightPalette.line,
)

/** Цвета IC Group. night = true — тёмная тема (вечером экран не слепит). */
@Composable
fun IcVendingTheme(night: Boolean = false, content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalIcPalette provides if (night) NightPalette else DayPalette) {
        MaterialTheme(
            colorScheme = if (night) DarkColors else LightColors,
            typography = Typography,
            content = content,
        )
    }
}
