package kz.icgroup.vending.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import kotlinx.coroutines.delay
import kz.icgroup.vending.Screen
import kz.icgroup.vending.VendingController
import kz.icgroup.vending.ui.theme.Ic
import java.util.Calendar

/** Ночная ли сейчас тема. auto — тёмная с 20:00 до 7:00 по часам автомата. */
@Composable
fun rememberNight(mode: String): Boolean {
    var hour by remember { mutableIntStateOf(Calendar.getInstance().get(Calendar.HOUR_OF_DAY)) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(30_000)
            hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        }
    }
    return when (mode) {
        "night" -> true
        "day" -> false
        else -> hour >= 20 || hour < 7
    }
}

/** Корень интерфейса: показывает экран, который выбрал контроллер. */
@Composable
fun AppRoot(controller: VendingController, onAndroidSettings: () -> Unit, onCloseApp: () -> Unit) {
    var pinOpen by remember { mutableStateOf(false) }

    // Автомат работает как киоск: кнопка «Назад» ничего не делает.
    BackHandler(enabled = true) { }

    Box(
        Modifier
            .fillMaxSize()
            .background(Ic.colors.background)
            // Замечаем любое касание (не перехватывая его): от этого зависит заставка.
            .pointerInput(Unit) {
                awaitPointerEventScope {
                    while (true) {
                        awaitPointerEvent(PointerEventPass.Initial)
                        controller.touched()
                    }
                }
            },
    ) {
        when (val screen = controller.screen) {
            Screen.Setup -> SetupScreen(controller, onAndroidSettings)
            Screen.Catalog -> CatalogScreen(controller, onServiceRequest = { pinOpen = true })
            Screen.Idle -> IdleScreen(controller)
            is Screen.FreeConfirm -> FreeConfirmScreen(controller, screen)
            is Screen.Pay -> PayScreen(controller, screen, onCancel = { controller.cancelPayment() })
            is Screen.Dispensing -> DispensingScreen(controller, screen)
            is Screen.Message -> MessageScreen(controller, screen)
            Screen.Service -> ServiceScreen(controller, onAndroidSettings, onCloseApp)
        }

        if (pinOpen && controller.screen == Screen.Catalog) {
            PinDialog(
                check = { controller.checkPin(it) },
                onSuccess = {
                    pinOpen = false
                    controller.openService()
                },
                onDismiss = { pinOpen = false },
            )
        }
    }
}
