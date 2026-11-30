package kz.icgroup.vending

import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kz.icgroup.vending.data.Api
import kz.icgroup.vending.data.ApiException
import kz.icgroup.vending.data.CellInfo
import kz.icgroup.vending.data.Config
import kz.icgroup.vending.data.OrderInfo
import kz.icgroup.vending.hw.SpringBoard
import kz.icgroup.vending.ui.Lang
import java.security.MessageDigest
import java.util.UUID

/** Что сейчас на экране. */
sealed interface Screen {
    object Setup : Screen
    object Catalog : Screen
    /** Заставка: через минуту без касаний на витрине. */
    object Idle : Screen
    /** Товар с ценой 0: подтверждение «Получить». */
    data class FreeConfirm(val cell: CellInfo) : Screen
    /** deadline — момент по SystemClock.elapsedRealtime(), когда истекает QR; total — сколько секунд было вначале. */
    data class Pay(val order: OrderInfo, val deadline: Long, val total: Int) : Screen
    /** amount: null — неизвестно (выдача после перезапуска), 0 — бесплатно. */
    data class Dispensing(val cell: Int, val title: String, val amount: Int?) : Screen
    /** until — когда сообщение само закроется (SystemClock.elapsedRealtime()). */
    data class Message(val type: Msg, val orderId: String?, val until: Long) : Screen
    object Service : Screen
}

/** Итоги и сбои, которые видит покупатель. Тексты — в ui/Strings.kt. */
enum class Msg { DONE, REFUNDED, FREE_FAILED, HELP, EXPIRED, PAY_FAILED, NO_CONNECTION, LATER, DENIED }

/**
 * Вся логика автомата: витрина → оплата → выдача → результат.
 * Экраны только показывают состояние отсюда и вызывают методы.
 */
class VendingController(val config: Config, private val scope: CoroutineScope) {

    private val api = Api(config)
    private var board = SpringBoard(config.serialPath)

    var screen by mutableStateOf<Screen>(Screen.Catalog)
        private set
    var cells by mutableStateOf<List<CellInfo>>(emptyList())
        private set
    var online by mutableStateOf(false)
        private set
    var kaspiReady by mutableStateOf(false)
        private set
    var machineName by mutableStateOf("")
        private set
    var supportPhone by mutableStateOf("")
        private set
    var lang by mutableStateOf(Lang.RU)
        private set
    var themeMode by mutableStateOf(config.themeMode)
        private set
    /** Идёт создание заказа: витрина показывает «Создаём QR…». */
    var busy by mutableStateOf(false)
        private set
    /** Короткое сообщение об ошибке на витрине или в настройках. */
    var notice by mutableStateOf<String?>(null)
    /** Строка результата на сервисном экране. */
    var serviceLog by mutableStateOf("")
        private set

    private var pollJob: Job? = null
    private var flowJob: Job? = null
    private var lastTouch = SystemClock.elapsedRealtime()

    private val flowActive: Boolean
        get() = flowJob?.isActive == true

    val pinFromServer: Boolean
        get() = config.serverPinHash != null

    // ── запуск ──

    fun start() {
        pollJob?.cancel()
        flowJob?.cancel()
        if (!config.isConfigured) {
            screen = Screen.Setup
            return
        }
        screen = Screen.Catalog
        pollJob = scope.launch {
            recoverJournal()
            while (isActive) {
                if (screen.isShowcase()) refreshState()
                // Результат выдачи не дошёл до сервера (не было связи): досылаем, когда связь вернулась.
                if (online && !flowActive && screen.isShowcase() && config.loadJournal() != null) recoverJournal()
                // Минута без касаний: заставка, язык обратно на русский.
                val quiet = SystemClock.elapsedRealtime() - lastTouch
                if (screen == Screen.Catalog && !busy && quiet > IDLE_MS) {
                    screen = Screen.Idle
                    lang = Lang.RU
                    notice = null
                }
                // Ушли с экрана бесплатного товара, не нажав «Получить».
                if (screen is Screen.FreeConfirm && !busy && quiet > 30_000) screen = Screen.Catalog
                delay(5_000)
            }
        }
    }

    private fun Screen.isShowcase() = this == Screen.Catalog || this == Screen.Idle || this == Screen.Service

    fun shutdown() {
        pollJob?.cancel()
        flowJob?.cancel()
        board.disconnect()
    }

    /** Любое касание экрана (для заставки). */
    fun touched() {
        lastTouch = SystemClock.elapsedRealtime()
    }

    fun wake() {
        touched()
        if (screen == Screen.Idle) screen = Screen.Catalog
    }

    fun chooseLang(value: Lang) {
        lang = value
    }

    fun chooseTheme(mode: String) {
        config.themeMode = mode
        themeMode = mode
    }

    private suspend fun refreshState() {
        try {
            val s = api.state()
            cells = s.cells
            kaspiReady = s.kaspiReady
            machineName = s.name
            supportPhone = s.supportPhone
            config.serverPinSalt = s.servicePin?.salt
            config.serverPinHash = s.servicePin?.hash
            online = true
            val active = s.activeOrder
            if (active != null && !flowActive && screen.isShowcase() && screen != Screen.Service && config.loadJournal() == null) {
                when (active.stage) {
                    // Остался неоплаченный заказ от прошлого покупателя: закрываем.
                    "pay" -> try {
                        api.cancel(active.id)
                    } catch (e: ApiException) {
                        // не страшно, сервер закроет его сам по сроку
                    }
                    // Оплачен, но не выдан (например, автомат перезагрузился): выдаём.
                    "dispense" -> flowJob = scope.launch { dispense(active.id, active.cell, active.title, active.amount, null) }
                }
            }
        } catch (e: ApiException) {
            online = false
        }
    }

    // ── покупка ──

    /** Можно ли нажать на ячейку прямо сейчас. Бесплатным товарам кассир Kaspi не нужен. */
    fun canBuy(cell: CellInfo?): Boolean =
        cell != null && cell.available && online && !busy && !flowActive && (cell.price == 0 || kaspiReady)

    fun buy(cell: CellInfo) {
        touched()
        if (!canBuy(cell)) return
        notice = null
        if (cell.price == 0) {
            screen = Screen.FreeConfirm(cell)
            return
        }
        startOrder(cell.number)
    }

    /** Кнопка «Получить» на экране бесплатного товара. */
    fun confirmFree() {
        touched()
        val free = screen as? Screen.FreeConfirm ?: return
        if (busy) return
        startOrder(free.cell.number) // экран остаётся, пока сервер не ответит
    }

    fun cancelFree() {
        touched()
        if (screen is Screen.FreeConfirm && !busy) screen = Screen.Catalog
    }

    private fun startOrder(cellNumber: Int) {
        if (flowActive) return
        flowJob = scope.launch {
            busy = true
            val order = try {
                api.createOrder(cellNumber)
            } catch (e: ApiException) {
                notice = e.message
                null
            } finally {
                busy = false
            }
            when {
                order == null -> if (screen is Screen.FreeConfirm) screen = Screen.Catalog
                // Бесплатный товар: сервер сразу разрешает выдачу.
                order.stage == "dispense" -> dispense(order.id, order.cell, order.title, order.amount, null)
                order.stage == "pay" -> payLoop(order)
                else -> showOutcome(order)
            }
        }
    }

    private fun payScreen(order: OrderInfo, total: Int) =
        Screen.Pay(order, SystemClock.elapsedRealtime() + order.secondsLeft * 1000L, total)

    private suspend fun payLoop(first: OrderInfo) {
        var order = first
        val total = first.secondsLeft.coerceAtLeast(1)
        screen = payScreen(order, total)
        // Сервер сам закрывает заказ через ~70 с после срока QR. Это запас на случай, если он молчит.
        val giveUpAt = SystemClock.elapsedRealtime() + (order.secondsLeft + 150) * 1000L
        while (true) {
            delay(1_500)
            try {
                order = api.order(order.id)
            } catch (e: ApiException) {
                if (SystemClock.elapsedRealtime() > giveUpAt) {
                    showMessage(Msg.NO_CONNECTION, order.id, 15)
                    return
                }
                continue // связь мигнула: QR остаётся на экране, пробуем дальше
            }
            when (order.stage) {
                "pay" -> screen = payScreen(order, total)
                "dispense" -> {
                    dispense(order.id, order.cell, order.title, order.amount, null)
                    return
                }
                else -> {
                    showOutcome(order)
                    return
                }
            }
        }
    }

    /** Кнопка «Отмена» на экране оплаты. */
    fun cancelPayment() {
        val pay = screen as? Screen.Pay ?: return
        flowJob?.cancel()
        screen = Screen.Catalog
        scope.launch {
            try {
                api.cancel(pay.order.id)
            } catch (e: ApiException) {
                // сервер закроет заказ сам; если оплата всё же пройдёт, он вернёт деньги
            }
            refreshState()
        }
    }

    // ── выдача ──

    /**
     * existingToken != null — продолжаем выдачу после перезапуска (разрешение уже запрашивали,
     * но мотор не трогали). Сервер на тот же token снова ответит «можно».
     */
    private suspend fun dispense(orderId: String, cell: Int, title: String, amount: Int?, existingToken: String?) {
        screen = Screen.Dispensing(cell, title, amount)
        val token = existingToken ?: UUID.randomUUID().toString()
        val journal = Config.Journal(orderId, cell, token, "requested")
        config.saveJournal(journal)

        val allowed: Boolean? = try {
            retrying { api.dispenseStart(orderId, token) }
        } catch (e: ApiException) {
            false
        }
        if (allowed == null) {
            // Сервер недоступен. Журнал оставляем: при следующем запуске продолжим.
            showMessage(Msg.LATER, orderId, 15)
            return
        }
        if (!allowed) {
            config.saveJournal(null)
            showMessage(Msg.DENIED, orderId, 15)
            return
        }

        config.saveJournal(journal.copy(phase = "motor_sent"))
        val code = when (board.spin(cell)) {
            SpringBoard.SpinResult.OK -> "ok"
            SpringBoard.SpinResult.MOTOR_ERROR -> "motor_error"
            SpringBoard.SpinResult.NOT_SENT -> "motor_error" // команда не ушла: мотор не крутился, можно возвращать деньги
            SpringBoard.SpinResult.NO_REPLY -> "no_reply"
        }
        config.saveJournal(journal.copy(phase = code))
        report(journal.copy(phase = code))
    }

    /** Сообщает серверу результат выдачи и показывает покупателю итог. */
    private suspend fun report(journal: Config.Journal) {
        val order: OrderInfo? = try {
            retrying { api.dispenseResult(journal.orderId, journal.token, journal.phase) }
        } catch (e: ApiException) {
            config.saveJournal(null) // сервер отказал по существу: повторять бессмысленно
            null
        }
        if (order != null) config.saveJournal(null)

        when {
            journal.phase == "ok" -> showMessage(Msg.DONE, journal.orderId, DONE_SECONDS)
            order != null -> showOutcome(order)
            else -> showMessage(Msg.DENIED, journal.orderId, 15)
        }
    }

    private suspend fun showOutcome(order: OrderInfo) {
        when (order.stage) {
            "done" -> showMessage(Msg.DONE, order.id, DONE_SECONDS)
            "refunded", "refunding" -> showMessage(Msg.REFUNDED, order.id, 12)
            "closed" -> when {
                order.amount == 0 -> showMessage(Msg.FREE_FAILED, order.id, 8)
                order.status == "expired" -> showMessage(Msg.EXPIRED, order.id, 8)
                else -> showMessage(Msg.PAY_FAILED, order.id, 8)
            }
            else -> showMessage(Msg.HELP, order.id, 25)
        }
    }

    private suspend fun showMessage(type: Msg, orderId: String?, seconds: Int) {
        val msg = Screen.Message(type, orderId, SystemClock.elapsedRealtime() + seconds * 1000L)
        screen = msg
        while (screen === msg && SystemClock.elapsedRealtime() < msg.until) delay(250)
        if (screen === msg) screen = Screen.Catalog
        touched()
        refreshState()
    }

    /** Кнопки «Купить ещё» / «Выбрать товар» на экранах итога. */
    fun dismissMessage() {
        touched()
        if (screen is Screen.Message) screen = Screen.Catalog
    }

    /** Продолжение после перезапуска приложения или отключения питания. */
    private suspend fun recoverJournal() {
        val j = config.loadJournal() ?: return
        when (j.phase) {
            "requested" -> dispense(j.orderId, j.cell, "", null, j.token)
            // Питание пропало посреди команды мотору: выдан ли товар, неизвестно. Решит человек.
            "motor_sent" -> report(j.copy(phase = "unknown"))
            else -> report(j)
        }
    }

    /** Повторяет запрос при сбоях связи. null — так и не дозвонились. Ошибки вида 4xx пробрасывает. */
    private suspend fun <T> retrying(times: Int = 10, block: suspend () -> T): T? {
        repeat(times) {
            try {
                return block()
            } catch (e: ApiException) {
                if (!e.isNetwork) throw e
                delay(3_000)
            }
        }
        return null
    }

    // ── сервисный режим ──

    /** PIN из админки важнее местного: так его можно сбросить удалённо. */
    fun checkPin(pin: String): Boolean {
        val salt = config.serverPinSalt
        val hash = config.serverPinHash
        if (salt != null && hash != null) return sha256(salt + pin).equals(hash, ignoreCase = true)
        return pin == config.pin
    }

    fun openService() {
        if (flowActive) return
        serviceLog = ""
        screen = Screen.Service
        scope.launch { refreshState() }
    }

    fun closeService() {
        touched()
        screen = if (config.isConfigured) Screen.Catalog else Screen.Setup
    }

    fun testMotor(cell: Int) {
        if (flowActive) return
        flowJob = scope.launch {
            serviceLog = "Ячейка $cell: крутим…"
            val result = board.spin(cell)
            serviceLog = when (result) {
                SpringBoard.SpinResult.OK -> "Ячейка $cell: мотор отработал"
                SpringBoard.SpinResult.MOTOR_ERROR -> "Ячейка $cell: плата сообщила об ошибке мотора"
                SpringBoard.SpinResult.NO_REPLY -> "Ячейка $cell: плата не ответила"
                SpringBoard.SpinResult.NOT_SENT -> "Порт ${config.serialPath} не открылся: ${board.lastError ?: "неизвестная ошибка"}"
            }
        }
    }

    fun setStock(cell: Int, stock: Int) {
        if (stock < 0) return
        scope.launch {
            try {
                api.setStock(cell, stock)
                refreshState()
            } catch (e: ApiException) {
                serviceLog = "Остаток не сохранён: ${e.message}"
            }
        }
    }

    /** Сохраняет настройки и проверяет связь с сервером. PIN меняется в админке. */
    fun saveSettings(serverUrl: String, token: String, serialPath: String) {
        if (flowActive) return
        notice = null
        config.serverUrl = serverUrl
        config.token = token
        if (serialPath.trim() != config.serialPath) {
            config.serialPath = serialPath.ifBlank { Config.DEFAULT_SERIAL }
            board.disconnect()
            board = SpringBoard(config.serialPath)
        }
        if (!config.isConfigured) {
            notice = "Укажите адрес сервера и токен автомата"
            return
        }
        flowJob = scope.launch {
            try {
                api.state()
                start()
            } catch (e: ApiException) {
                notice = if (e.code == 401) "Сервер не узнал токен автомата" else e.message
            }
        }
    }

    companion object {
        const val IDLE_MS = 60_000L
        const val DONE_SECONDS = 8

        fun shortId(orderId: String): String = orderId.take(8).uppercase()

        private fun sha256(text: String): String =
            MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it) }
    }
}
