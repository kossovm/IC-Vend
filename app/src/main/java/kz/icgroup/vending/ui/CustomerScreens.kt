package kz.icgroup.vending.ui

import android.os.SystemClock
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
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
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kz.icgroup.vending.Msg
import kz.icgroup.vending.R
import kz.icgroup.vending.Screen
import kz.icgroup.vending.VendingController
import kz.icgroup.vending.data.CellInfo
import kz.icgroup.vending.ui.theme.Ic
import kz.icgroup.vending.ui.theme.IcBlue
import kz.icgroup.vending.ui.theme.IcGreen
import kz.icgroup.vending.ui.theme.IcRed
import kz.icgroup.vending.ui.theme.KaspiRed
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Полки шкафа сверху вниз: 01 и 02 — широкие, дальше по две ячейки. Экран повторяет шкаф. */
private val SHELVES = listOf(listOf(1), listOf(2), listOf(3, 4), listOf(5, 6), listOf(7, 8))

private val CardShape = RoundedCornerShape(20.dp)

/** Сколько штук считается «мало»: на карточке появляется «Осталось N шт.». */
private const val LOW_STOCK = 2

private fun VendingController.cell(number: Int): CellInfo? = cells.firstOrNull { it.number == number }

private fun CellInfo?.titleOr(number: Int, s: Strings): String =
    if (this == null || title.isBlank()) "${s.cell} ${twoDigits(number)}" else title

// ── шапка ──

@Composable
private fun Logo(modifier: Modifier) {
    Image(painter = painterResource(R.drawable.ic_group_logo), contentDescription = "IC Group", modifier = modifier)
}

@Composable
private fun SmallHeader(right: @Composable () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Logo(Modifier.width(50.dp).height(48.dp))
        Spacer(Modifier.weight(1f))
        right()
    }
}

@Composable
private fun LangSwitch(controller: VendingController) {
    val c = Ic.colors
    Row(Modifier.clip(RoundedCornerShape(14.dp)).background(c.chip).padding(4.dp)) {
        for (lang in Lang.entries) {
            val on = controller.lang == lang
            Text(
                text = lang.label,
                color = if (on) c.text else c.textSoft,
                fontSize = 15.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier
                    .clip(RoundedCornerShape(10.dp))
                    .background(if (on) c.surface else Color.Transparent)
                    .clickable { controller.chooseLang(lang) }
                    .padding(horizontal = 12.dp, vertical = 9.dp),
            )
        }
    }
}

@Composable
private fun KaspiChip() {
    Text(
        "Kaspi QR",
        color = Color.White,
        fontSize = 14.sp,
        fontWeight = FontWeight.Bold,
        modifier = Modifier.clip(RoundedCornerShape(20.dp)).background(KaspiRed).padding(horizontal = 12.dp, vertical = 6.dp),
    )
}

// ── витрина ──

@Composable
fun CatalogScreen(controller: VendingController, onServiceRequest: () -> Unit) {
    val s = strings(controller.lang)
    val c = Ic.colors

    Box(Modifier.fillMaxSize().background(c.background)) {
        Column(Modifier.fillMaxSize()) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 18.dp, bottom = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Logo(
                    Modifier
                        .height(64.dp)
                        .width(66.dp)
                        // Долгое нажатие на логотип открывает вход в сервисный режим.
                        .pointerInput(Unit) { detectTapGestures(onLongPress = { onServiceRequest() }) },
                )
                Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)) {
                    Text(s.choose, color = c.text, fontSize = 28.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(s.payBy, color = c.textSoft, fontSize = 16.sp, maxLines = 1)
                }
                Spacer(Modifier.width(8.dp))
                LangSwitch(controller)
            }

            val banner = when {
                !controller.online -> s.offline
                !controller.kaspiReady && controller.cells.any { it.available && it.price > 0 } -> s.payUnavailable
                else -> controller.notice
            }
            if (banner != null) {
                Text(
                    text = "⚠  $banner",
                    color = Color.White,
                    fontSize = 16.sp,
                    modifier = Modifier
                        .padding(start = 16.dp, end = 16.dp, bottom = 10.dp)
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(IcRed)
                        .padding(horizontal = 16.dp, vertical = 12.dp),
                )
            }

            Column(
                modifier = Modifier.weight(1f).fillMaxWidth().padding(start = 16.dp, end = 16.dp, bottom = 14.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                for (shelf in SHELVES) {
                    Row(
                        modifier = Modifier.weight(1f).fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        for (number in shelf) {
                            val cell = controller.cell(number)
                            CellCard(
                                number = number,
                                cell = cell,
                                narrow = shelf.size > 1,
                                clickable = controller.canBuy(cell),
                                s = s,
                                modifier = Modifier.weight(1f).fillMaxHeight(),
                                onClick = { if (cell != null) controller.buy(cell) },
                            )
                        }
                    }
                }
            }

            Footer(controller, s)
        }

        if (controller.busy) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(c.shade)
                    .pointerInput(Unit) { detectTapGestures { } },
                contentAlignment = Alignment.Center,
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    CircularProgressIndicator(color = IcGreen)
                    Spacer(Modifier.height(16.dp))
                    Text(s.creatingQr, color = c.text, fontSize = 20.sp)
                }
            }
        }
    }
}

@Composable
private fun Footer(controller: VendingController, s: Strings) {
    val c = Ic.colors
    Box(Modifier.fillMaxWidth().height(1.dp).background(c.line))
    Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp)) {
        Text(s.receipt, color = c.textSoft, fontSize = 14.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
        if (controller.supportPhone.isNotBlank()) {
            Spacer(Modifier.width(12.dp))
            Text("${s.help}: ${controller.supportPhone}", color = c.textSoft, fontSize = 14.sp, maxLines = 1)
        }
    }
}

@Composable
private fun CellCard(
    number: Int,
    cell: CellInfo?,
    narrow: Boolean,
    clickable: Boolean,
    s: Strings,
    modifier: Modifier,
    onClick: () -> Unit,
) {
    val c = Ic.colors
    Row(
        modifier = modifier
            .alpha(if (clickable) 1f else 0.5f)
            .clip(CardShape)
            .background(c.surface)
            .border(1.dp, c.line, CardShape)
            .clickable(enabled = clickable, onClick = onClick)
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        ProductPhoto(
            number = number,
            url = cell?.imageUrl,
            modifier = Modifier
                .fillMaxHeight(if (narrow) 0.72f else 1f)
                .aspectRatio(1f, matchHeightConstraintsFirst = true),
        )
        Spacer(Modifier.width(if (narrow) 10.dp else 14.dp))
        Column(Modifier.weight(1f)) {
            Text(
                text = cell.titleOr(number, s),
                color = c.text,
                fontSize = if (narrow) 18.sp else 20.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                lineHeight = if (narrow) 22.sp else 24.sp,
            )
            Spacer(Modifier.height(6.dp))
            val info = cell?.takeIf { it.available }
            when {
                info == null -> Text(s.outOfStock, color = c.textSoft, fontSize = 16.sp)
                info.price == 0 -> Text(s.free, color = c.price, fontSize = if (narrow) 22.sp else 26.sp, fontWeight = FontWeight.Bold)
                else -> Text(money(info.price), color = c.price, fontSize = if (narrow) 22.sp else 26.sp, fontWeight = FontWeight.Bold, maxLines = 1)
            }
            if (info != null && info.stock <= LOW_STOCK) {
                Spacer(Modifier.height(6.dp))
                Text(
                    s.low(info.stock),
                    color = c.amber,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier.clip(RoundedCornerShape(10.dp)).background(c.amberBg).padding(horizontal = 9.dp, vertical = 3.dp),
                )
            }
        }
    }
}

// ── бесплатный товар ──

@Composable
fun FreeConfirmScreen(controller: VendingController, screen: Screen.FreeConfirm) {
    val s = strings(controller.lang)
    val c = Ic.colors
    val cell = screen.cell
    Column(Modifier.fillMaxSize().background(c.background)) {
        SmallHeader()
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 40.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            ProductPhoto(cell.number, cell.imageUrl, Modifier.size(220.dp), badge = 40.dp, shape = RoundedCornerShape(24.dp))
            Spacer(Modifier.height(24.dp))
            Text(cell.titleOr(cell.number, s), color = c.text, fontSize = 28.sp, fontWeight = FontWeight.Medium, textAlign = TextAlign.Center)
            Spacer(Modifier.height(8.dp))
            Text(s.free, color = c.price, fontSize = 36.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(20.dp))
            Text(s.freeTitle, color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Medium, textAlign = TextAlign.Center)
            Spacer(Modifier.height(6.dp))
            Text(s.freeText, color = c.textSoft, fontSize = 18.sp, textAlign = TextAlign.Center)
            val notice = controller.notice
            if (notice != null) {
                Spacer(Modifier.height(12.dp))
                Text(notice, color = IcRed, fontSize = 16.sp, textAlign = TextAlign.Center)
            }
        }
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            BigButton(s.get, primary = true, loading = controller.busy) { controller.confirmFree() }
            BigButton(s.cancel, primary = false, enabled = !controller.busy) { controller.cancelFree() }
        }
    }
}

// ── оплата ──

@Composable
fun PayScreen(controller: VendingController, pay: Screen.Pay, onCancel: () -> Unit) {
    val s = strings(controller.lang)
    val c = Ic.colors
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(500)
            now = SystemClock.elapsedRealtime()
        }
    }
    val secondsLeft = ((pay.deadline - now) / 1000L).coerceAtLeast(0L).toInt()
    val order = pay.order
    val scanned = order.scanned
    val cell = controller.cell(order.cell)

    Column(Modifier.fillMaxSize().background(c.background)) {
        SmallHeader { KaspiChip() }
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            // что покупаем
            Row(
                modifier = Modifier.fillMaxWidth().clip(CardShape).background(c.surface).border(1.dp, c.line, CardShape).padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ProductPhoto(order.cell, cell?.imageUrl, Modifier.size(84.dp), badge = 28.dp)
                Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)) {
                    Text(if (order.title.isNotBlank()) order.title else cell.titleOr(order.cell, s), color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text("${s.cell} ${twoDigits(order.cell)}", color = c.textSoft, fontSize = 16.sp)
                }
                Spacer(Modifier.width(12.dp))
                Text(money(order.amount), color = c.price, fontSize = 34.sp, fontWeight = FontWeight.Bold, maxLines = 1)
            }
            Spacer(Modifier.height(18.dp))

            // QR остаётся на белой карточке и ночью: так его надёжнее сканирует камера
            Box(
                modifier = Modifier
                    .weight(1f, fill = false)
                    .fillMaxWidth(0.74f)
                    .aspectRatio(1f)
                    .clip(RoundedCornerShape(24.dp))
                    .background(Color.White)
                    .border(1.dp, c.line, RoundedCornerShape(24.dp))
                    .padding(14.dp),
                contentAlignment = Alignment.Center,
            ) {
                val qr = order.qr
                if (qr != null) QrCode(qr, Modifier.fillMaxSize()) else CircularProgressIndicator(color = IcGreen)
                if (scanned) {
                    Column(
                        modifier = Modifier.fillMaxSize().clip(RoundedCornerShape(16.dp)).background(c.shade),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center,
                    ) {
                        Box(Modifier.size(84.dp).clip(CircleShape).background(IcGreen), contentAlignment = Alignment.Center) {
                            Text("✓", color = Color.White, fontSize = 46.sp, fontWeight = FontWeight.Bold)
                        }
                        Spacer(Modifier.height(10.dp))
                        Text(s.scannedShort, color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Medium)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))

            // статус
            Row(verticalAlignment = Alignment.CenterVertically) {
                PulseDot(if (scanned) IcGreen else KaspiRed)
                Spacer(Modifier.width(10.dp))
                Text(
                    text = when {
                        secondsLeft == 0 -> s.checking
                        scanned -> s.scanned
                        else -> s.waitPay
                    },
                    color = c.text,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Medium,
                    textAlign = TextAlign.Center,
                )
            }
            Spacer(Modifier.height(14.dp))

            // шаги
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Step(1, s.step1, done = true, Modifier.weight(1f))
                Step(2, s.step2, done = scanned, Modifier.weight(1f))
                Step(3, s.step3, done = false, Modifier.weight(1f))
            }
            Spacer(Modifier.height(16.dp))

            // время
            val frac = secondsLeft.toFloat() / pay.total
            Row(Modifier.fillMaxWidth()) {
                Text(s.timeLeft, color = c.textSoft, fontSize = 16.sp, modifier = Modifier.weight(1f))
                Text("${secondsLeft / 60}:${twoDigits(secondsLeft % 60)}", color = c.text, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            }
            Spacer(Modifier.height(6.dp))
            Box(Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp)).background(c.chip)) {
                Box(
                    Modifier
                        .fillMaxWidth(frac.coerceIn(0f, 1f))
                        .fillMaxHeight()
                        .clip(RoundedCornerShape(4.dp))
                        .background(if (frac < 0.2f) KaspiRed else IcGreen),
                )
            }
            Spacer(Modifier.height(14.dp))
            Text(s.receipt, color = c.textSoft, fontSize = 16.sp, textAlign = TextAlign.Center)
        }
        Box(Modifier.padding(20.dp)) { BigButton(s.cancel, primary = false, onClick = onCancel) }
    }
}

@Composable
private fun PulseDot(color: Color) {
    val t = rememberInfiniteTransition(label = "pulse")
    val a by t.animateFloat(1f, 0.3f, infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "pulseAlpha")
    Box(Modifier.size(12.dp).alpha(a).clip(CircleShape).background(color))
}

@Composable
private fun Step(n: Int, text: String, done: Boolean, modifier: Modifier) {
    val c = Ic.colors
    val shape = RoundedCornerShape(14.dp)
    Column(
        modifier = modifier
            .clip(shape)
            .background(c.surface)
            .border(if (done) 2.dp else 1.dp, if (done) IcGreen else c.line, shape)
            .padding(horizontal = 8.dp, vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(n.toString(), color = c.text, fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Text(text, color = if (done) c.text else c.textSoft, fontSize = 15.sp, textAlign = TextAlign.Center, lineHeight = 19.sp)
    }
}

// ── выдача ──

@Composable
fun DispensingScreen(controller: VendingController, screen: Screen.Dispensing) {
    val s = strings(controller.lang)
    val c = Ic.colors
    val cell = controller.cell(screen.cell)
    val title = if (screen.title.isNotBlank()) screen.title else cell.titleOr(screen.cell, s)
    Column(Modifier.fillMaxSize().background(c.background)) {
        SmallHeader()
        CenteredContent {
            if (screen.amount != null) {
                Text(
                    text = if (screen.amount == 0) "✓  ${s.free}" else "✓  ${s.paid} · ${money(screen.amount)}",
                    color = c.button,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier.clip(RoundedCornerShape(20.dp)).background(c.chip).padding(horizontal = 16.dp, vertical = 8.dp),
                )
                Spacer(Modifier.height(26.dp))
            }
            Box(Modifier.size(200.dp), contentAlignment = Alignment.Center) {
                SpinningRing(Modifier.fillMaxSize(), stroke = 8.dp)
                ProductPhoto(screen.cell, cell?.imageUrl, Modifier.size(140.dp), badge = null, shape = CircleShape)
            }
            Spacer(Modifier.height(34.dp))
            Text(s.dispensing, color = c.text, fontSize = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
            Spacer(Modifier.height(12.dp))
            Text("$title\n${s.dispensingSub}", color = c.textSoft, fontSize = 22.sp, textAlign = TextAlign.Center, lineHeight = 30.sp)
        }
    }
}

@Composable
private fun SpinningRing(modifier: Modifier, stroke: Dp) {
    val track = Ic.colors.chip
    val t = rememberInfiniteTransition(label = "ring")
    val angle by t.animateFloat(0f, 360f, infiniteRepeatable(tween(1000, easing = LinearEasing)), label = "ringAngle")
    Canvas(modifier.rotate(angle)) {
        val w = stroke.toPx()
        val arcSize = Size(size.width - w, size.height - w)
        val topLeft = Offset(w / 2, w / 2)
        drawArc(track, 0f, 360f, useCenter = false, topLeft = topLeft, size = arcSize, style = Stroke(w))
        drawArc(IcGreen, -90f, 90f, useCenter = false, topLeft = topLeft, size = arcSize, style = Stroke(w, cap = StrokeCap.Round))
    }
}

@Composable
private fun ColumnScope.CenteredContent(content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier = Modifier.weight(1f).fillMaxWidth().padding(horizontal = 40.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
        content = content,
    )
}

// ── итоги ──

@Composable
fun MessageScreen(controller: VendingController, msg: Screen.Message) {
    val s = strings(controller.lang)
    val c = Ic.colors
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    LaunchedEffect(msg) {
        while (true) {
            delay(250)
            now = SystemClock.elapsedRealtime()
        }
    }
    val secondsLeft = ((msg.until - now + 999) / 1000L).coerceAtLeast(0L).toInt()

    if (msg.type == Msg.DONE) {
        Column(Modifier.fillMaxSize().background(c.background)) {
            SmallHeader()
            CenteredContent {
                Circle(IcGreen, "✓")
                Text(s.take, color = c.text, fontSize = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
                Spacer(Modifier.height(12.dp))
                Text(s.thanks, color = c.textSoft, fontSize = 22.sp, textAlign = TextAlign.Center)
                Spacer(Modifier.height(30.dp))
                PushHint(s)
                Spacer(Modifier.height(18.dp))
                Text(s.backIn(secondsLeft), color = c.textSoft, fontSize = 17.sp)
            }
            Box(Modifier.padding(20.dp)) { BigButton(s.buyMore, primary = true) { controller.dismissMessage() } }
        }
    } else {
        ProblemMessage(controller, msg, s)
    }
}

@Composable
private fun ProblemMessage(controller: VendingController, msg: Screen.Message, s: Strings) {
    val c = Ic.colors
    Column(Modifier.fillMaxSize().background(c.background)) {
        SmallHeader()
        val problem = msg.type in setOf(Msg.HELP, Msg.NO_CONNECTION, Msg.LATER, Msg.DENIED)
        val (title, text) = when (msg.type) {
            Msg.REFUNDED -> s.refundTitle to s.refundText
            Msg.FREE_FAILED -> s.freeFailTitle to s.freeFailText
            Msg.HELP -> s.helpTitle to s.helpText
            Msg.EXPIRED -> s.expiredTitle to s.expiredText
            Msg.PAY_FAILED -> s.payFailedTitle to s.payFailedText
            Msg.NO_CONNECTION -> s.noConnTitle to s.noConnText
            Msg.LATER -> s.noConnTitle to s.laterText
            Msg.DENIED -> s.deniedTitle to s.deniedText
            Msg.DONE -> s.take to s.thanks
        }
        CenteredContent {
            Circle(if (problem) IcRed else IcBlue, if (problem) "!" else "i")
            Text(title, color = c.text, fontSize = 34.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center, lineHeight = 40.sp)
            Spacer(Modifier.height(12.dp))
            Text(text, color = c.textSoft, fontSize = 22.sp, textAlign = TextAlign.Center, lineHeight = 30.sp)
            val orderId = msg.orderId
            if (problem && orderId != null) {
                Spacer(Modifier.height(26.dp))
                Column(
                    modifier = Modifier
                        .clip(RoundedCornerShape(16.dp))
                        .background(c.surface)
                        .border(1.dp, c.line, RoundedCornerShape(16.dp))
                        .padding(horizontal = 24.dp, vertical = 16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(s.orderNo, color = c.textSoft, fontSize = 16.sp)
                    Text(
                        VendingController.shortId(orderId),
                        color = c.text,
                        fontSize = 34.sp,
                        fontWeight = FontWeight.Bold,
                        fontFamily = FontFamily.Monospace,
                        letterSpacing = 2.sp,
                    )
                }
                if (controller.supportPhone.isNotBlank()) {
                    Spacer(Modifier.height(14.dp))
                    Text("${s.help}: ${controller.supportPhone}", color = c.textSoft, fontSize = 18.sp)
                }
            }
        }
        Box(Modifier.padding(20.dp)) { BigButton(s.chooseItem, primary = false) { controller.dismissMessage() } }
    }
}

@Composable
private fun Circle(color: Color, symbol: String) {
    Box(Modifier.size(140.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
        Text(symbol, color = Color.White, fontSize = 80.sp, fontWeight = FontWeight.Bold)
    }
    Spacer(Modifier.height(32.dp))
}

/** Схема: окошко PUSH внизу шкафа, толкнуть и забрать. */
@Composable
private fun PushHint(s: Strings) {
    val c = Ic.colors
    val t = rememberInfiniteTransition(label = "push")
    val blink by t.animateFloat(1f, 0.25f, infiniteRepeatable(tween(600), RepeatMode.Reverse), label = "pushAlpha")
    Row(
        modifier = Modifier.fillMaxWidth().clip(CardShape).background(c.surface).border(1.dp, c.line, CardShape).padding(18.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // шкаф: витрина сверху, окошко выдачи внизу справа
        Box(
            Modifier.width(120.dp).height(130.dp).clip(RoundedCornerShape(10.dp)).background(c.chip).border(2.dp, c.line, RoundedCornerShape(10.dp)),
        ) {
            Box(
                Modifier.align(Alignment.TopCenter).offset(y = 10.dp).width(68.dp).height(56.dp)
                    .clip(RoundedCornerShape(6.dp)).background(c.surface).border(2.dp, c.line, RoundedCornerShape(6.dp)),
            )
            Text("→", color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.align(Alignment.BottomStart).offset(x = 22.dp, y = (-18).dp))
            Box(
                Modifier.align(Alignment.BottomEnd).offset(x = (-14).dp, y = (-12).dp).width(44.dp).height(32.dp)
                    .alpha(blink).clip(RoundedCornerShape(4.dp)).background(IcGreen),
                contentAlignment = Alignment.Center,
            ) {
                Text("PUSH", color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold)
            }
        }
        Spacer(Modifier.width(18.dp))
        Column {
            Text(s.pushTitle, color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(6.dp))
            Text(s.pushText, color = c.textSoft, fontSize = 17.sp)
            Spacer(Modifier.height(6.dp))
            Text(s.receipt, color = c.textSoft, fontSize = 17.sp)
        }
    }
}

// ── заставка ──

@Composable
fun IdleScreen(controller: VendingController) {
    val s = strings(controller.lang)
    val c = Ic.colors
    var clock by remember { mutableStateOf("") }
    var index by remember { mutableIntStateOf(0) }
    LaunchedEffect(Unit) {
        val fmt = SimpleDateFormat("HH:mm", Locale.getDefault())
        var tick = 0
        while (true) {
            clock = fmt.format(Date())
            if (tick % 4 == 0) index++
            tick++
            delay(1_000)
        }
    }
    val items = controller.cells.filter { it.available }
    val t = rememberInfiniteTransition(label = "idle")
    val breathe by t.animateFloat(1f, 0.45f, infiniteRepeatable(tween(1200), RepeatMode.Reverse), label = "idleAlpha")

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(c.background)
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { controller.wake() }
            .padding(horizontal = 40.dp, vertical = 60.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(clock, color = c.textSoft, fontSize = 22.sp)
        Logo(Modifier.width(200.dp).height(194.dp))
        if (items.isNotEmpty()) {
            val cell = items[index % items.size]
            Row(
                modifier = Modifier.fillMaxWidth(0.85f).clip(CardShape).background(c.surface).border(1.dp, c.line, CardShape).padding(18.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                ProductPhoto(cell.number, cell.imageUrl, Modifier.size(120.dp))
                Spacer(Modifier.width(18.dp))
                Column {
                    Text(cell.titleOr(cell.number, s), color = c.text, fontSize = 24.sp, fontWeight = FontWeight.Medium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(
                        if (cell.price == 0) s.free else money(cell.price),
                        color = c.price,
                        fontSize = 32.sp,
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
        } else {
            Spacer(Modifier.height(1.dp))
        }
        Text(s.tap, color = c.text, fontSize = 26.sp, fontWeight = FontWeight.Medium, textAlign = TextAlign.Center, modifier = Modifier.alpha(breathe))
    }
}
