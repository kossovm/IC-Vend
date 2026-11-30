package kz.icgroup.vending.ui

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kz.icgroup.vending.VendingController
import kz.icgroup.vending.ui.theme.Ic
import kz.icgroup.vending.ui.theme.IcBlue
import kz.icgroup.vending.ui.theme.IcGreen
import kz.icgroup.vending.ui.theme.IcRed

// ── ввод PIN ──

private const val PIN_MAX_FAILS = 5
private const val PIN_LOCK_MS = 30_000L

@Composable
fun PinDialog(check: (String) -> Boolean, onSuccess: () -> Unit, onDismiss: () -> Unit) {
    val c = Ic.colors
    var pin by remember { mutableStateOf("") }
    var wrong by remember { mutableStateOf(false) }
    var fails by remember { mutableIntStateOf(0) }
    var lockedUntil by remember { mutableLongStateOf(0L) }
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(lockedUntil) {
        while (SystemClock.elapsedRealtime() < lockedUntil) {
            now = SystemClock.elapsedRealtime()
            delay(500)
        }
        now = SystemClock.elapsedRealtime()
    }
    val lockLeft = ((lockedUntil - now) / 1000L).coerceAtLeast(0L)

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xAA000000))
            .pointerInput(Unit) { detectTapGestures { } }, // нажатия не проходят на витрину под окном
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .width(380.dp)
                .clip(RoundedCornerShape(24.dp))
                .background(c.surface)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Сервисный режим", color = c.text, fontSize = 24.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(8.dp))
            Text(
                text = when {
                    lockLeft > 0 -> "Слишком много попыток. Подождите $lockLeft с"
                    wrong -> "Неверный PIN"
                    else -> "Введите PIN"
                },
                color = if (wrong || lockLeft > 0) IcRed else c.textSoft,
                fontSize = 16.sp,
            )
            Spacer(Modifier.height(16.dp))
            Text(text = if (pin.isEmpty()) " " else "●".repeat(pin.length), color = c.text, fontSize = 32.sp)
            Spacer(Modifier.height(16.dp))

            val keys = listOf(
                listOf("1", "2", "3"),
                listOf("4", "5", "6"),
                listOf("7", "8", "9"),
                listOf("⌫", "0", "OK"),
            )
            for (row in keys) {
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    for (key in row) {
                        PinKey(key) {
                            if (lockLeft > 0) return@PinKey
                            when (key) {
                                "⌫" -> pin = pin.dropLast(1)
                                "OK" -> if (check(pin)) {
                                    onSuccess()
                                } else {
                                    wrong = true
                                    pin = ""
                                    fails++
                                    if (fails >= PIN_MAX_FAILS) {
                                        fails = 0
                                        lockedUntil = SystemClock.elapsedRealtime() + PIN_LOCK_MS
                                    }
                                }
                                else -> if (pin.length < 8) {
                                    pin += key
                                    wrong = false
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(14.dp))
            }
            TextButton(onClick = onDismiss) { Text("Отмена", fontSize = 18.sp, color = IcBlue) }
        }
    }
}

@Composable
private fun PinKey(label: String, onClick: () -> Unit) {
    val c = Ic.colors
    Box(
        modifier = Modifier
            .size(84.dp)
            .clip(CircleShape)
            .background(c.chip)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = c.text, fontSize = 26.sp, fontWeight = FontWeight.Medium)
    }
}

// ── первая настройка ──

@Composable
fun SetupScreen(controller: VendingController, onAndroidSettings: () -> Unit) {
    val c = Ic.colors
    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(c.background)
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(24.dp),
    ) {
        Text("Настройка автомата", color = c.text, fontSize = 30.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        Text(
            "Адрес сервера и токен выдаёт администратор (создание автомата на сервере).",
            color = c.textSoft,
            fontSize = 16.sp,
        )
        Spacer(Modifier.height(20.dp))
        SettingsForm(controller)
        Spacer(Modifier.height(24.dp))
        // Моторы можно проверить и без сервера.
        OutlinedButton(onClick = { controller.openService() }, modifier = Modifier.fillMaxWidth()) {
            Text("Тест моторов", fontSize = 16.sp)
        }
        Spacer(Modifier.height(8.dp))
        OutlinedButton(onClick = onAndroidSettings, modifier = Modifier.fillMaxWidth()) {
            Text("Настройки Android (Wi-Fi)", fontSize = 16.sp)
        }
    }
}

@Composable
private fun SettingsForm(controller: VendingController) {
    val config = controller.config
    var url by remember { mutableStateOf(config.serverUrl) }
    var token by remember { mutableStateOf(config.token) }
    var serial by remember { mutableStateOf(config.serialPath) }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedTextField(
            value = url,
            onValueChange = { url = it },
            label = { Text("Адрес сервера, например http://192.168.1.10:8080") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = token,
            onValueChange = { token = it },
            label = { Text("Токен автомата") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        OutlinedTextField(
            value = serial,
            onValueChange = { serial = it },
            label = { Text("Порт платы моторов") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        val notice = controller.notice
        if (notice != null) Text(notice, color = IcRed, fontSize = 16.sp)
        Button(
            onClick = { controller.saveSettings(url, token, serial) },
            modifier = Modifier.fillMaxWidth().height(56.dp),
        ) {
            Text("Сохранить и проверить связь", fontSize = 18.sp)
        }
    }
}

// ── сервисный режим ──

@Composable
fun ServiceScreen(controller: VendingController, onAndroidSettings: () -> Unit, onCloseApp: () -> Unit) {
    val c = Ic.colors
    val byNumber = controller.cells.associateBy { it.number }
    val cardShape = RoundedCornerShape(16.dp)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(c.background)
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(20.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Сервисный режим", color = c.text, fontSize = 28.sp, fontWeight = FontWeight.Bold)
                if (controller.machineName.isNotBlank()) Text(controller.machineName, color = c.textSoft, fontSize = 16.sp)
            }
            Button(onClick = { controller.closeService() }) { Text("К витрине", fontSize = 16.sp) }
        }
        Spacer(Modifier.height(12.dp))
        Column(
            Modifier.fillMaxWidth().clip(cardShape).background(c.surface).border(1.dp, c.line, cardShape).padding(14.dp),
        ) {
            StatusLine("Сервер", if (controller.online) "на связи" else "нет связи", controller.online)
            StatusLine("Оплата Kaspi", if (controller.kaspiReady) "кассир подключён" else "кассир не подключён", controller.kaspiReady)
            StatusLine("Плата моторов", controller.config.serialPath, true)
            StatusLine(
                "PIN",
                if (controller.pinFromServer) "задан в админке" else "местный (по умолчанию 0000), задайте в админке",
                controller.pinFromServer,
            )
        }
        if (controller.serviceLog.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(
                controller.serviceLog,
                color = c.text,
                fontSize = 16.sp,
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(c.surface)
                    .border(1.dp, c.line, RoundedCornerShape(12.dp))
                    .padding(12.dp),
            )
        }

        Spacer(Modifier.height(20.dp))
        Text("Ячейки", color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Text(
            "«Тест» крутит пружину один раз: товар выпадет, остаток не изменится. Остатки сразу уходят на сервер.",
            color = c.textSoft,
            fontSize = 14.sp,
        )
        Spacer(Modifier.height(8.dp))
        for (number in 1..8) {
            val cell = byNumber[number]
            val stock = cell?.stock ?: 0
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 4.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(c.surface)
                    .border(1.dp, c.line, RoundedCornerShape(14.dp))
                    .padding(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ProductPhoto(number, cell?.imageUrl, Modifier.size(52.dp), badge = null, shape = RoundedCornerShape(10.dp))
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        text = twoDigits(number) + " · " + (if (cell == null || cell.title.isBlank()) "Ячейка $number" else cell.title),
                        color = c.text,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Medium,
                        maxLines = 1,
                    )
                    Text(
                        text = when {
                            cell == null -> "нет данных"
                            cell.price == 0 -> "бесплатно"
                            else -> money(cell.price)
                        },
                        color = c.textSoft,
                        fontSize = 14.sp,
                    )
                }
                OutlinedButton(onClick = { controller.setStock(number, stock - 1) }, enabled = cell != null && stock > 0) {
                    Text("−", fontSize = 20.sp)
                }
                Text(
                    stock.toString(),
                    color = if (stock > 0) c.text else IcRed,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.width(44.dp),
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                )
                OutlinedButton(onClick = { controller.setStock(number, stock + 1) }, enabled = cell != null) {
                    Text("+", fontSize = 20.sp)
                }
                Spacer(Modifier.width(6.dp))
                OutlinedButton(onClick = { controller.testMotor(number) }) { Text("Тест", fontSize = 16.sp) }
            }
        }

        Spacer(Modifier.height(20.dp))
        Text("Тема экрана", color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Text("«Авто» — тёмная с 20:00 до 7:00 по часам автомата.", color = c.textSoft, fontSize = 14.sp)
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((mode, label) in listOf("auto" to "Авто", "day" to "День", "night" to "Ночь")) {
                val on = controller.themeMode == mode
                Text(
                    label,
                    color = if (on) c.onButton else c.text,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier
                        .clip(RoundedCornerShape(12.dp))
                        .background(if (on) c.button else c.surface)
                        .border(1.dp, if (on) c.button else c.line, RoundedCornerShape(12.dp))
                        .clickable { controller.chooseTheme(mode) }
                        .padding(horizontal = 20.dp, vertical = 12.dp),
                )
            }
        }

        Spacer(Modifier.height(20.dp))
        Text("Подключение", color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        SettingsForm(controller)

        Spacer(Modifier.height(20.dp))
        OutlinedButton(onClick = onAndroidSettings, modifier = Modifier.fillMaxWidth()) {
            Text("Настройки Android", fontSize = 16.sp)
        }
        Spacer(Modifier.height(8.dp))
        OutlinedButton(onClick = onCloseApp, modifier = Modifier.fillMaxWidth()) {
            Text("Закрыть приложение", fontSize = 16.sp, color = IcRed)
        }
    }
}

@Composable
private fun StatusLine(name: String, value: String, ok: Boolean) {
    val c = Ic.colors
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 3.dp)) {
        Box(Modifier.size(11.dp).clip(CircleShape).background(if (ok) IcGreen else IcRed))
        Spacer(Modifier.width(8.dp))
        Text("$name: $value", color = c.text, fontSize = 16.sp)
    }
}
